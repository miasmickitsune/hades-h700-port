import hashlib
import io
import json
import pathlib
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import install_h700 as m
import finalize_hades as fmod


def make_deb(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tar:
        for name, data in members.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    data = buf.getvalue()
    header = f"{'data.tar.xz/':16}{0:12}{0:6}{0:6}{'100644':8}{len(data):10}".encode() + b"`\n"
    return b"!<arch>\n" + header + data + (b"\n" if len(data) % 2 else b"")


class PublicFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.f = m.PublicInstaller(self.root)
        self.f.game.mkdir(parents=True)
        self.game, self.ports = self.f.game, self.f.ports
        loader = self.game / "hdloader"
        loader.write_bytes(b"mock loader")
        loader.chmod(0o755)
        (self.game / "lib").mkdir()
        (self.game / "lib/libhades.so").write_bytes(b"mock")
        (self.game / "local.apk").write_bytes(b"mock")
        (self.game / "hd.cfg").write_text("apk=local.apk\nlibhades_so=lib/libhades.so\nfiles=files\nfilemap=eb58c\nwidth=640\nheight=360\n")
        self.mod = self.game / "Mods/TexturasMetade"
        self.mod.mkdir(parents=True)
        (self.mod / "modfile.txt.off").write_text("mock local mod")
        (self.mod / "data").write_bytes(b"x" * (1024 * 1024))
        (self.ports / "Hades.sh").write_text("original launcher")
        (self.ports / "Other.sh").write_text("other")
        (self.ports / "Hades.png").write_bytes(b"local cover mock")
        (self.game / "save.dat").write_bytes(b"save")
        self.prefs = self.game / "files/Library/Preferences/hades-port.cfg"
        self.prefs.parent.mkdir(parents=True)
        self.prefs.write_text("fps=60\nres=90\nother=keep\n")

    def apply(self):
        self.f.preflight()
        libdir = self.root / "mock-runtime"
        libdir.mkdir()
        self.f.libs = {name: libdir / name for name in m.LIBS}
        for path in self.f.libs.values():
            path.write_bytes(b"mock")
        self.f.icd = {"ICD": {"library_path": "/storage/roms/ports/hades/runtime-h700/libvulkan_panfrost.so"}}
        with patch.object(fmod, "check_elf"):
            self.f.apply()

    def test_dry_run_and_apply_rollback(self):
        before = self.prefs.read_bytes()
        self.f.preflight()
        self.assertFalse(self.f.backup.exists())
        self.assertFalse((self.mod/"modfile.txt").exists())
        self.apply()
        self.assertIn("width=512", (self.game/"hd.h700.cfg").read_text())
        self.assertIn("wsi=fake", (self.game/"hd.h700.cfg").read_text())
        self.assertIn("fps=30", self.prefs.read_text())
        self.assertIn("other=keep", self.prefs.read_text())
        self.assertEqual((self.game/"save.dat").read_bytes(), b"save")
        self.assertTrue((self.mod/"modfile.txt").exists())
        self.assertEqual(ET.parse(self.ports/"gamelist.xml").findtext("game/image"), "./Hades.png")
        self.f.rollback()
        self.assertEqual(self.prefs.read_bytes(), before)
        self.assertEqual((self.ports/"Hades.sh").read_text(), "original launcher")
        self.assertFalse((self.mod/"modfile.txt").exists())
        self.assertFalse(self.f.runtime.exists())
        self.assertEqual((self.game/"save.dat").read_bytes(), b"save")

    def test_finish_and_refuse_reinstall(self):
        self.apply()
        self.f.purge()
        self.assertTrue(self.f.runtime.exists())
        self.assertFalse(self.f.backup.exists())
        with self.assertRaises(RuntimeError):
            self.f.preflight()

    def test_missing_local_content(self):
        (self.game/"local.apk").unlink()
        with self.assertRaises(RuntimeError):
            self.f.preflight()
        self.assertFalse(self.f.backup.exists())

    def test_incompatible_config(self):
        p = self.game/"hd.cfg"
        p.write_text(p.read_text().replace("filemap=eb58c","filemap=unknown"))
        with self.assertRaises(RuntimeError):
            self.f.preflight()

    def test_outside_file_refused(self):
        p = self.game/"hd.cfg"
        (self.ports/"outside.apk").write_bytes(b"x")
        p.write_text(p.read_text().replace("apk=local.apk","apk=../outside.apk"))
        with self.assertRaises(RuntimeError):
            self.f.preflight()


class RuntimeTest(unittest.TestCase):
    def test_extract_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)
            raw=make_deb({"../bad":b"skip","usr/lib/libfoo.so.0.1":b"library"})
            m.extract_deb(raw,{"libfoo.so.0*":"libfoo.so.0"},path)
            self.assertEqual((path/"libfoo.so.0").read_bytes(),b"library")
            self.assertEqual(len(list(path.iterdir())),1)

    def test_offline_checksum_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)
            raw=make_deb({"usr/share/panfrost_icd.json":json.dumps({"ICD":{"library_path":"old"}}).encode()})
            (path/"fixture.deb").write_bytes(raw)
            target={"panfrost_icd.json":"panfrost_icd.json"}
            with patch.object(m,"PACKAGES",[("fixture.deb",hashlib.sha256(raw).hexdigest(),target)]):
                icd=m.runtime_files(path/"stage",path)
                self.assertEqual(icd["ICD"]["library_path"],str(path/"stage/libvulkan_panfrost.so"))
            with patch.object(m,"PACKAGES",[("fixture.deb","0"*64,target)]):
                with self.assertRaises(RuntimeError):
                    m.runtime_files(path/"bad-stage",path)
                self.assertFalse((path/"bad-stage/panfrost_icd.json").exists())

if __name__ == "__main__":
    unittest.main()

import hashlib
import io
import json
import pathlib
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile
import subprocess

import install_h700 as m


def mock_elf(shared=False):
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    header[16:18] = (3 if shared else 2).to_bytes(2, "little")
    header[18:20] = (183).to_bytes(2, "little")
    return header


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
        loader.write_bytes(mock_elf())
        loader.chmod(0o755)
        (self.game / "lib").mkdir()
        (self.game / "lib/libhades.so").write_bytes(mock_elf(shared=True))
        with zipfile.ZipFile(self.game / "local.apk", "w") as z:
            z.writestr("test", b"mock archive")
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
        with patch.object(m, "check_elf"):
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

    def test_dependency_failure_rolls_back(self):
        self.f.preflight()
        libdir = self.root / "mock-runtime"
        libdir.mkdir()
        self.f.libs = {name: libdir / name for name in m.LIBS}
        for path in self.f.libs.values():
            path.write_bytes(b"mock")
        self.f.icd = {"ICD": {"library_path": "mock"}}
        with patch.object(m, "check_elf", side_effect=RuntimeError("missing library")):
            with self.assertRaises(RuntimeError):
                self.f.apply()
        self.assertFalse(self.f.backup.exists())
        self.assertFalse(self.f.runtime.exists())
        self.assertEqual((self.ports/"Hades.sh").read_text(), "original launcher")

    def test_incomplete_textures_refused(self):
        (self.mod/"data").unlink()
        with self.assertRaises(RuntimeError):
            self.f.preflight()

    def test_duplicate_config_refused(self):
        cfg = self.game/"hd.cfg"
        cfg.write_text(cfg.read_text() + "width=512\n")
        with self.assertRaises(RuntimeError):
            self.f.preflight()

    def test_no_cover_is_optional(self):
        (self.ports/"Hades.png").unlink()
        self.apply()
        self.assertIsNone(ET.parse(self.ports/"gamelist.xml").find("game/image"))

    def test_wrong_architecture_refused(self):
        loader = self.game / "hdloader"
        payload = mock_elf()
        payload[18:20] = (62).to_bytes(2, "little")
        loader.write_bytes(payload)
        with self.assertRaisesRegex(RuntimeError, "AArch64"):
            self.f.preflight()

    def test_invalid_apk_refused(self):
        (self.game / "local.apk").write_bytes(b"not a ZIP")
        with self.assertRaisesRegex(RuntimeError, "ZIP/APK"):
            self.f.preflight()

    def test_symlinked_preferences_refused(self):
        self.prefs.unlink()
        foreign = self.root / "unrelated.cfg"
        foreign.write_text("preserve")
        self.prefs.symlink_to(foreign)
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            self.f.preflight()
        self.assertEqual(foreign.read_text(), "preserve")

    def test_unexpected_manifest_path_refused(self):
        self.apply()
        unrelated = self.root / "other-data"
        unrelated.write_text("keep")
        state = json.loads(self.f.manifest.read_text())
        state["created"].append(str(unrelated))
        self.f.manifest.write_text(json.dumps(state))
        with self.assertRaisesRegex(RuntimeError,"Unexpected created path"):
            self.f.rollback()
        self.assertEqual(unrelated.read_text(), "keep")
        self.assertTrue(self.f.backup.exists())

    def test_interrupted_move_intent_rollback(self):
        path = self.ports / "Hades.sh"
        self.f.backup.mkdir(parents=True)
        dest = self.f.backup / "files/0/Hades.sh"
        self.f.state["moved"].append([str(path), str(dest)])
        self.f.save()
        # The original still exists because the move never happened.
        self.f.rollback()
        self.assertEqual(path.read_text(), "original launcher")

    def test_retry_after_restored_original(self):
        self.apply()
        self.f.state = self.f.read_state()
        self.f.state["status"] = "rolling-back"
        # Simulate an interrupted rollback after new artifacts were removed
        # and the final original was restored, but before journal update.
        for name in reversed(self.f.state["created"]):
            path = pathlib.Path(name)
            if path.is_dir():
                import shutil
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
        self.f.state["created"] = []
        self.f.save()
        src,dst = map(pathlib.Path,self.f.state["moved"][-1])
        dst.replace(src)
        self.f.rollback()
        self.assertEqual((self.ports/"Hades.sh").read_text(),"original launcher")
        self.assertFalse(self.f.backup.exists())

    def test_save_changed_gamelist_for_recovery(self):
        self.apply()
        xml = self.ports/"gamelist.xml"
        xml.write_text("<gameList><game><path>./Other.sh</path></game></gameList>")
        self.f.rollback()
        recovered = list(self.f.cache.glob("hades-h700-gamelist-recovery-*/gamelist-*.xml"))
        self.assertEqual(len(recovered), 1)
        self.assertIn("Other.sh", recovered[0].read_text())

    def test_parallel_operation_lock(self):
        with m.operation_lock(self.f.cache):
            with self.assertRaisesRegex(RuntimeError,"Another installer"):
                with m.operation_lock(self.f.cache):
                    pass

    def test_keep_other_gamelist_entries(self):
        xml = self.ports/"gamelist.xml"
        before = b'<gameList><game><path>./Other.sh</path><name>Other</name><playcount>4</playcount></game><game><path>./Hades.sh</path><name>Old title</name></game></gameList>'
        xml.write_bytes(before)
        self.apply()
        root = ET.parse(xml).getroot()
        self.assertEqual(root.find("game/playcount").text, "4")
        self.assertEqual([g.findtext("name") for g in root.findall("game")], ["Other", "Hades"])
        self.f.rollback()
        self.assertEqual(xml.read_bytes(), before)

    def test_complete_install_orchestration(self):
        commands = []
        def fake_runtime(directory, packages_dir):
            for name in m.LIBS:
                (directory/name).write_bytes(b"mock runtime")
            return {"ICD":{"library_path":"mock"}}
        def fake_run(args, **kwargs):
            commands.append(args)
            return subprocess.CompletedProcess(args, 0)
        with patch.object(m, "runtime_files", side_effect=fake_runtime), \
             patch.object(m, "probe") as probe, \
             patch.object(m, "check_elf"), \
             patch.object(m, "assert_game_closed"), \
             patch.object(m, "bash_check"), \
             patch.object(m.subprocess, "run", side_effect=fake_run):
            self.f.install()
        probe.assert_called_once()
        self.assertIn(["systemctl", "stop", "essway.service"], commands)
        self.assertIn(["systemctl", "start", "essway.service"], commands)
        self.assertTrue(self.f.runtime.exists())
        self.assertTrue((self.game/"files/Documents/Hades/Supergiant Games/Hades/HadesPortPlayer").is_dir())
        self.f.rollback()
        self.assertEqual((self.ports/"Hades.sh").read_text(), "original launcher")

    def test_probe_failure_leaves_existing_files(self):
        before = (self.ports/"Hades.sh").read_bytes()
        with patch.object(m, "runtime_files", return_value={"ICD":{"library_path":"mock"}}), \
             patch.object(m, "probe", side_effect=RuntimeError("GPU unavailable")):
            with self.assertRaisesRegex(RuntimeError, "GPU unavailable"):
                self.f.install()
        self.assertFalse(self.f.backup.exists())
        self.assertFalse(self.f.runtime.exists())
        self.assertEqual((self.ports/"Hades.sh").read_bytes(), before)

    def test_no_purge_incomplete_transaction(self):
        self.f.backup.mkdir(parents=True)
        self.f.save()
        with self.assertRaisesRegex(RuntimeError,"refusing purge"):
            self.f.purge()
        self.assertTrue(self.f.backup.exists())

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

import importlib.util
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import json

spec=importlib.util.spec_from_file_location("finalize", Path(__file__).resolve().parents[1]/"finalize_hades.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

LAUNCHER='''#!/bin/bash
DIR="/storage/roms/ports/hades"
VKDIR="/storage/.cache/panvk-test"
export LD_LIBRARY_PATH="$VKDIR"
# H700 experimental direct Vulkan SDL
if grep -q '^wsi=sdl$' /storage/roms/ports/hades/hd.h700.cfg; then
    export LD_LIBRARY_PATH="/storage/.cache/hades-sdl-test:$LD_LIBRARY_PATH"
fi
export VK_ICD_FILENAMES="$VKDIR/panfrost_icd.json"
export VK_DRIVER_FILES="$VK_ICD_FILENAMES"
export PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1
export SDL_VULKAN_LIBRARY="$VKDIR/libvulkan.so.1"
export SDL_GAMECONTROLLER_USE_BUTTON_LABELS=0
cd "$DIR"
# H700 Mesa 26.3.3 fake WSI
if grep -q '^wsi=fake$' "$DIR/hd.h700.cfg"; then
    export VK_DRIVER_FILES="/storage/.cache/panvk-263/panfrost_icd.json"
fi
# H700 Mesa 26.3.3 direct Vulkan
if grep -q '^wsi=sdl$' "$DIR/hd.h700.cfg"; then
    export LD_LIBRARY_PATH="/storage/.cache/panvk-263:/storage/.cache/hades-sdl-test:$LD_LIBRARY_PATH"
fi
./hdloader -c hd.h700.cfg
'''
class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.f=m.Finalizer(self.root)
        self.f.game.mkdir(parents=True)
        self.f.cache.mkdir()
        self.game=self.f.game; self.ports=self.f.ports
        (self.game/"hdloader").write_bytes(b"mock loader")
        (self.game/"local-game-data.bin").write_bytes(b"opaque user material")
        (self.game/"save.dat").write_bytes(b"save")
        (self.game/"hd.h700.cfg").write_text("width=480\nheight=270\nwsi=fake\ntexhalf=1\nrefresh=60\npin=1\n")
        (self.ports/"Hades H700.sh").write_text(LAUNCHER)
        (self.ports/"Hades H700 Safe.sh").write_text("#!/bin/bash\n")
        (self.ports/"Hades.sh").write_text("original launcher")
        (self.ports/"Other.sh").write_text("unrelated port")
        (self.ports/"Hades.png").write_bytes(b"local cover placeholder")
        (self.ports/"gamelist.xml").write_text('<gameList><game><path>./Other.sh</path><name>Other</name></game><game><path>./Hades H700 Safe.sh</path><name>Hades Safe</name></game><game><path>./Hades.sh</path><name>Hades</name><playcount>4</playcount></game></gameList>')
        for d,files in {"panvk-263":["libvulkan_panfrost.so","libdisplay-info.so.3"],"panvk-test":["libvulkan.so.1","libbsd.so.0","libmd.so.0"],"hades-sdl-test":["libSDL2-2.0.so.0"]}.items():
            base=self.f.cache/d; base.mkdir()
            for name in files: (base/name).write_bytes(b"mock library")
        (self.f.cache/"panvk-263/panfrost_icd.json").write_text(json.dumps({"ICD":{"library_path":"old","api_version":"1.3.363"}}))
    def apply(self):
        self.f.preflight()
        with patch.object(m,"check_elf"):
            self.f.apply()
    def test_apply_rollback(self):
        original=(self.ports/"gamelist.xml").read_bytes()
        self.f.preflight()
        self.assertFalse(self.f.backup.exists())
        self.apply()
        self.assertFalse((self.ports/"Hades H700 Safe.sh").exists())
        self.assertFalse((self.ports/"Hades H700.sh").exists())
        self.assertTrue((self.ports/"Other.sh").exists())
        self.assertEqual((self.game/"save.dat").read_bytes(),b"save")
        self.assertEqual((self.game/"local-game-data.bin").read_bytes(),b"opaque user material")
        self.assertIn("width=512",(self.game/"hd.h700.cfg").read_text())
        self.assertNotIn("RuntimeMaxSec",(self.ports/"Hades.sh").read_text())
        self.assertIn("MemoryMax=600M",(self.ports/"Hades.sh").read_text())
        text=(self.game/"run-h700.sh").read_text()
        self.assertNotIn("panvk-test",text); self.assertNotIn("hades-sdl-test",text)
        self.assertIn("runtime-h700",text)
        entries=ET.parse(self.ports/"gamelist.xml").getroot().findall("game")
        self.assertEqual([g.findtext("name") for g in entries],["Other","Hades"])
        self.assertEqual(entries[1].findtext("playcount"),"4")
        self.f.rollback()
        self.assertEqual((self.ports/"gamelist.xml").read_bytes(),original)
        self.assertEqual((self.ports/"Hades H700.sh").read_text(),LAUNCHER)
        self.assertFalse(self.f.runtime.exists())
        self.assertTrue((self.f.cache/"panvk-test").exists())
    def test_purge(self):
        self.apply(); self.f.purge()
        self.assertFalse(self.f.backup.exists())
        self.assertTrue(self.f.runtime.exists())
        self.assertTrue((self.game/"save.dat").exists())
    def test_failed_dependency_safe(self):
        self.f.preflight()
        with patch.object(m,"check_elf",side_effect=RuntimeError("mock missing library")):
            with self.assertRaises(RuntimeError): self.f.apply()
        self.assertFalse(self.f.backup.exists())
        self.assertFalse(self.f.runtime.exists())
        self.assertTrue((self.ports/"Hades H700.sh").exists())
    def test_missing_runtime_refused(self):
        (self.f.cache/"panvk-test/libbsd.so.0").unlink()
        with self.assertRaises(RuntimeError): self.f.preflight()
        self.assertFalse(self.f.backup.exists())
if __name__=="__main__": unittest.main()

#!/usr/bin/env python3
"""Consolidate the locally tested H700 integration; never fetch or package game data."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

SAFE = r'''#!/bin/bash
# H700 experimental integration, normal-length sessions with RAM safeguards.
DIR=/storage/roms/ports/hades
UNIT=hades-h700-safe
CTL=$(command -v systemctl) || exit 1
[ -x "$DIR/run-h700.sh" ] || exit 1
if "$CTL" is-active --quiet "$UNIT.service"; then exit 0; fi
if ! grep -q '^/dev/zram' /proc/swaps; then
    modprobe zram 2>/dev/null || true
    ZDEV=$(zramctl --find --size 512M --algorithm lz4) || exit 1
    if ! [[ "$ZDEV" =~ ^/dev/zram[0-9]+$ ]]; then exit 1; fi
    if ! mkswap "$ZDEV" || ! swapon -p 100 "$ZDEV"; then
        zramctl --reset "$ZDEV" 2>/dev/null || true
        exit 1
    fi
fi
ENVARGS=()
for KEY in WAYLAND_DISPLAY XDG_RUNTIME_DIR DISPLAY SDL_VIDEODRIVER SDL_AUDIODRIVER SDL_GAMECONTROLLERCONFIG SDL_GAMECONTROLLERCONFIG_FILE PULSE_SERVER DBUS_SESSION_BUS_ADDRESS HOME LD_LIBRARY_PATH; do
    if [[ -v $KEY ]]; then ENVARGS+=(--setenv="$KEY=${!KEY}"); fi
done
systemd-run --collect --no-block --unit="$UNIT" \
    --property=MemoryAccounting=yes \
    --property=MemoryMax=600M \
    --property=MemorySwapMax=384M \
    --property=OOMPolicy=kill \
    --property=OOMScoreAdjust=500 \
    --property=TimeoutStopSec=10 \
    --property=KillMode=control-group \
    --property="ExecStopPost=$CTL --no-block start essway.service" \
    "${ENVARGS[@]}" /bin/bash "$DIR/h700-safe-run.sh"
'''

RUNNER = r'''#!/bin/bash
DIR=/storage/roms/ports/hades
exec > "$DIR/h700-memory.log" 2>&1
# Keep the last session's diagnostics, not a growing history.
systemctl stop essway.service || exit 1
systemctl is-active --quiet sway.service || exit 1
sleep 2
free -m
/bin/bash "$DIR/run-h700.sh" &
PID=$!
LOW=0
while kill -0 "$PID" 2>/dev/null; do
    AVAIL=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
    date
    free -m
    if [[ "$AVAIL" =~ ^[0-9]+$ ]] && [ "$AVAIL" -lt 90000 ]; then
        LOW=$((LOW + 1))
    else
        LOW=0
    fi
    if [ "$LOW" -ge 2 ]; then
        echo "Emergency exit: available RAM below 90 MB"
        systemctl --no-block stop hades-h700-safe.service
        exit 1
    fi
    sleep 3
done
wait "$PID"
'''

MARKERS = [
    "H700 experimental direct Vulkan SDL",
    "H700 Mesa 26.3.3 direct Vulkan",
    "H700 Mesa 26.3.3 fake WSI",
]
OLD_ROOT = [
    "Hades.sh", "Hades H700.sh", "Hades H700 Safe.sh",
    "Hades H700.sh.before-direct-vulkan.bak",
    "Hades H700.sh.before-mesa263.bak",
]
OLD_GAME = [
    "h700-safe-run.sh", "hd.h700.cfg", "use-mesa263",
    "hd.h700.cfg.before-direct-vulkan.bak", "hd.h700.cfg.before-mesa263.bak",
    "hd.h700.cfg.640x360-backup", "hd.h700.cfg.512x288-backup",
    "files/Library/Preferences/hades-port.cfg.res100-backup",
    "rocknix-h700-baseline.log", "rocknix-h700-sdl-failed.log",
    "rocknix-h700-vulkan10-failed.log", "rocknix-h700-direct-263-640x480.log",
    "rocknix-h700-640x360-baseline.log", "rocknix-h700-512x288.log",
    "h700-memory-test.log",
]
CACHE_NAMES = ["panvk-263", "panvk-test", "hades-sdl-test"]

def clean_launcher(text):
    for marker in MARKERS:
        text, count = re.subn(
            r"(?m)^# " + re.escape(marker) + r"\n[\s\S]*?^fi[ \t]*\n?",
            "", text, count=1)
        if marker in text:
            raise RuntimeError("Cannot safely remove test block: " + marker)
    for old in ("panvk-test", "panvk-263"):
        text = text.replace("/storage/.cache/" + old,
                            "/storage/roms/ports/hades/runtime-h700")
    if "/storage/.cache/hades-sdl-test" in text:
        raise RuntimeError("Unexpected alternate SDL reference; aborting")
    if "hd.h700.cfg" not in text or "runtime-h700" not in text:
        raise RuntimeError("Launcher does not match the tested integration")
    # Existing launcher controls and log behavior remain unchanged.
    return text

def set_config(text):
    for k, v in {"width":"512", "height":"288", "wsi":"fake", "texhalf":"1"}.items():
        text, n = re.subn(r"(?m)^" + k + r"=.*$", k + "=" + v, text)
        if n != 1:
            raise RuntimeError("Expected exactly one config key: " + k)
    return text

def parse_metadata(path, cover):
    if path.exists():
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        root = ET.parse(path, parser=parser).getroot()
        if root.tag != "gameList":
            raise RuntimeError("Unexpected gamelist root in " + str(path))
    else:
        root = ET.Element("gameList")
    aliases = {"Hades.sh", "Hades H700.sh", "Hades H700 Safe.sh"}
    entry = None
    for game in list(root.findall("game")):
        val = game.findtext("path", "").strip()
        name = Path(val).name
        if name not in aliases:
            continue
        if not (val in {name, "./" + name, "/storage/roms/ports/" + name,
                        "/storage/games-internal/roms/ports/" + name}):
            continue
        if entry is None and name == "Hades.sh":
            entry = game
        else:
            root.remove(game)
    if entry is None:
        entry = ET.SubElement(root, "game")
    fields = {
        "path": "./Hades.sh", "name": "Hades",
        "desc": "Action roguelike by Supergiant Games. Experimental H700 integration: observed gameplay around 13–19 FPS; not a stable 20 FPS port.",
        "developer": "Supergiant Games", "publisher": "Supergiant Games",
        "genre": "Action / Roguelike", "players": "1",
        "releasedate": "20200917T000000",
    }
    if cover:
        fields["image"] = cover
    for key, val in fields.items():
        node = entry.find(key)
        if node is None:
            node = ET.SubElement(entry, key)
        node.text = val
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

def bash_check(text):
    subprocess.run(["bash", "-n"], input=text, text=True, check=True)

def check_elf(file, runtime):
    env = dict(os.environ, LD_LIBRARY_PATH=str(runtime))
    r = subprocess.run(["ldd", "-r", str(file)], env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode or re.search(r"not found|undefined symbol", r.stdout, re.I):
        raise RuntimeError("Library validation failed: " + str(file) + "\n" + r.stdout)

class Finalizer:
    def __init__(self, storage=Path("/storage")):
        self.storage = storage
        self.ports = storage / "roms/ports"
        self.game = self.ports / "hades"
        self.cache = storage / ".cache"
        self.backup = self.cache / "hades-finalize-rollback"
        self.manifest = self.backup / "manifest.json"
        self.runtime = self.game / "runtime-h700"
        self.stage = self.game / ".runtime-h700-stage"
        self.state = {"status":"in-progress","moved":[],"created":[]}
    def save(self):
        self.manifest.write_text(json.dumps(self.state, indent=2) + "\n")
    def preflight(self):
        if self.backup.exists() or self.runtime.exists() or self.stage.exists() or (self.game / "run-h700.sh").exists():
            raise RuntimeError("Existing finalization/stage detected; use --rollback or --purge first.")
        if not self.game.is_dir():
            raise RuntimeError("Expected Hades directory missing: " + str(self.game))
        if not (self.game / "hdloader").is_file():
            raise RuntimeError("Existing hdloader missing. This is not a game installer.")
        self.inner = clean_launcher((self.ports / "Hades H700.sh").read_text())
        self.cfg = set_config((self.game / "hd.h700.cfg").read_text())
        for text in (SAFE, RUNNER, self.inner):
            bash_check(text)
        self.libs = {
            "libvulkan_panfrost.so": self.cache / "panvk-263/libvulkan_panfrost.so",
            "libdisplay-info.so.3": self.cache / "panvk-263/libdisplay-info.so.3",
            "libvulkan.so.1": self.cache / "panvk-test/libvulkan.so.1",
            "libbsd.so.0": self.cache / "panvk-test/libbsd.so.0",
            "libmd.so.0": self.cache / "panvk-test/libmd.so.0",
        }
        for file in self.libs.values():
            if not file.is_file():
                raise RuntimeError("Missing already-installed runtime: " + str(file))
        self.icd = json.loads((self.cache / "panvk-263/panfrost_icd.json").read_text())
        self.icd["ICD"]["library_path"] = "/storage/roms/ports/hades/runtime-h700/libvulkan_panfrost.so"
        self.cover = next((f"./{p}" for p in ["Hades.png", "hades/hades-cover.png"]
                           if (self.ports / p).is_file()), None)
        if not self.cover:
            print("WARNING: No local cover found; leaving existing image metadata unchanged.")
        lists = [
            self.ports / "gamelist.xml",
            self.storage / ".config/emulationstation/gamelists/ports/gamelist.xml",
            self.storage / ".emulationstation/gamelists/ports/gamelist.xml",
        ]
        active = [p for p in lists if p.is_file()] or lists[:1]
        self.metadata = {p:parse_metadata(p, self.cover) for p in active}
        self.cleanup = [self.ports / p for p in OLD_ROOT] + [self.game / p for p in OLD_GAME] + [self.cache / p for p in CACHE_NAMES]
        # Also preserve the current input gamelist(s) for rollback.
        self.cleanup += list(self.metadata)
        self.cleanup = list(dict.fromkeys(self.cleanup))
        print("Will prepare one launcher:", self.ports / "Hades.sh")
        print("Will reuse local cover:", self.cover or "none")
        print("Will consolidate", len(self.libs), "runtime files and preserve game data/saves.")
        for p in self.cleanup:
            if p.exists() or p.is_symlink():
                print("  retire/replace:", p)
        print("Rollback directory:", self.backup)
    def move_old(self, path):
        if not (path.exists() or path.is_symlink()):
            return
        dest = self.backup / "files" / str(len(self.state["moved"])) / path.name
        dest.parent.mkdir(parents=True)
        shutil.move(str(path), str(dest))
        self.state["moved"].append([str(path), str(dest)])
        self.save()
    def record_create(self, path):
        self.state["created"].append(str(path))
        self.save()
    def write_new(self, path, contents, executable=False):
        if path.exists() or path.is_symlink():
            raise RuntimeError("Refusing overwrite: " + str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        self.record_create(path)
        path.write_bytes(contents if isinstance(contents, bytes) else contents.encode())
        if executable: path.chmod(0o755)
    def apply(self):
        self.backup.mkdir(parents=True)
        self.save()
        try:
            self.record_create(self.stage)
            self.stage.mkdir()
            for name, file in self.libs.items():
                shutil.copy2(file, self.stage / name, follow_symlinks=True)
            (self.stage / "libvulkan.so").symlink_to("libvulkan.so.1")
            (self.stage / "panfrost_icd.json").write_text(json.dumps(self.icd, indent=2) + "\n")
            check_elf(self.stage / "libvulkan_panfrost.so", self.stage)
            check_elf(self.game / "hdloader", self.stage)
            self.record_create(self.runtime)
            self.stage.rename(self.runtime)
            for p in self.cleanup:
                self.move_old(p)
            self.write_new(self.game / "run-h700.sh", self.inner, True)
            self.write_new(self.game / "h700-safe-run.sh", RUNNER, True)
            self.write_new(self.game / "hd.h700.cfg", self.cfg)
            self.write_new(self.ports / "Hades.sh", SAFE, True)
            for p, content in self.metadata.items():
                self.write_new(p, content)
            self.state["status"] = "applied"
            self.save()
            print("APPLIED. Test one launch before removing the rollback backup. No game data or saves were moved.")
        except BaseException:
            print("Apply failed; attempting rollback.", file=sys.stderr)
            self.rollback()
            raise
    def rollback(self):
        if not self.manifest.is_file():
            raise RuntimeError("No rollback manifest found")
        state = json.loads(self.manifest.read_text())
        for name in reversed(state["created"]):
            p = Path(name)
            if p.is_dir() and not p.is_symlink():
                if p not in (self.runtime, self.stage):
                    raise RuntimeError("Refusing to remove unknown directory: " + str(p))
                shutil.rmtree(p)
            elif p.exists() or p.is_symlink():
                p.unlink()
        for src, dst in reversed(state["moved"]):
            src, dst = Path(src), Path(dst)
            if dst.exists() or dst.is_symlink():
                if src.exists() or src.is_symlink():
                    raise RuntimeError("Rollback conflict: " + str(src))
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
        shutil.rmtree(self.backup)
        print("ROLLBACK COMPLETE. Original files restored.")
    def purge(self):
        if not self.manifest.is_file():
            raise RuntimeError("No rollback manifest found")
        state = json.loads(self.manifest.read_text())
        if state.get("status") != "applied" or not self.runtime.is_dir() or not (self.ports / "Hades.sh").is_file():
            raise RuntimeError("Final installation not confirmed; refusing purge")
        shutil.rmtree(self.backup)
        print("PURGED. Experimental launcher backups and old caches removed; final runtime retained.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--apply",action="store_true")
    group.add_argument("--rollback",action="store_true")
    group.add_argument("--purge",action="store_true")
    args=parser.parse_args()
    f=Finalizer()
    if not (args.apply or args.rollback or args.purge):
        f.preflight()
        print("DRY RUN ONLY. Use --apply to consolidate.")
        return
    if os.geteuid()!=0:
        raise RuntimeError("Run under the ROCKNIX root SSH session")
    if subprocess.run(["systemctl","is-active","--quiet","hades-h700-safe.service"]).returncode==0:
        raise RuntimeError("Close Hades before applying or cleaning files.")
    if args.purge:
        f.purge()
        return
    # Avoid EmulationStation overwriting gamelist.xml during changes.
    was_running = subprocess.run(["systemctl","is-active","--quiet","essway.service"]).returncode==0
    if was_running:
        subprocess.run(["systemctl","stop","essway.service"],check=True)
    try:
        if args.apply:
            f.preflight()
            f.apply()
        else: f.rollback()
    finally:
        if was_running:
            subprocess.run(["systemctl","start","essway.service"],check=True)
if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:",e,file=sys.stderr)
        sys.exit(1)

#!/usr/bin/env python3
"""Reproduce the H700 integration using local, authorized, compatible loader/game files.
Only checksum-pinned public graphics/runtime packages are downloaded.
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from contextlib import contextmanager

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

def parse_metadata(path, cover):
    if path.exists():
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        root = ET.parse(path, parser=parser).getroot()
        if root.tag != "gameList":
            raise RuntimeError("Unexpected gamelist root in " + str(path))
    else:
        root = ET.Element("gameList")
    aliases = {"Hades.sh"}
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
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
    if r.returncode or re.search(r"not found|undefined symbol", r.stdout, re.I):
        raise RuntimeError("Library validation failed: " + str(file) + "\n" + r.stdout)

def require_arm64_elf(path, label):
    with path.open("rb") as fh:
        header = fh.read(64)
    # ELF64, little-endian, ELF version 1, AArch64 (EM_AARCH64 = 183).
    if (len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01"
            or int.from_bytes(header[18:20], "little") != 183
            or int.from_bytes(header[16:18], "little") not in (2, 3)):
        raise RuntimeError(label + " is not an AArch64 ELF executable/shared object: " + str(path))


def sync_directory(path):
    # Best effort: some removable filesystem drivers do not support directory fsync.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def atomic_write(path, contents, mode=0o644):
    data = contents if isinstance(contents, bytes) else contents.encode("utf-8")
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fchmod(fh.fileno(), mode)
            os.fsync(fh.fileno())
        tmp.replace(path)
        sync_directory(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


def digest_file(path):
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


class InstallTransaction:
    def __init__(self, storage=Path("/storage")):
        self.storage = storage
        self.ports = storage / "roms/ports"
        self.game = self.ports / "hades"
        self.cache = storage / ".cache"
        self.backup = self.cache / "hades-h700-install-rollback"
        self.manifest = self.backup / "manifest.json"
        self.runtime = self.game / "runtime-h700"
        self.stage = self.game / ".runtime-h700-stage"
        self.state = {"status":"in-progress","moved":[],"created":[]}
    def gamelists(self):
        return [self.ports / "gamelist.xml",
                self.storage / ".config/emulationstation/gamelists/ports/gamelist.xml",
                self.storage / ".emulationstation/gamelists/ports/gamelist.xml"]

    def mutable_files(self):
        return {self.ports / "Hades.sh", self.game / "hd.h700.cfg",
                self.game / "files/Library/Preferences/hades-port.cfg",
                self.game / "Mods/TexturasMetade/modfile.txt", *self.gamelists()}

    def safe_path(self, path):
        # The ROCKNIX ports directory can be a symlink to games-internal.
        # Mutations must stay below /storage; reject symlinks at or below the
        # actual target directory rather than letting root follow them.
        root = self.storage.resolve()
        if not path.resolve().is_relative_to(root):
            raise RuntimeError("Path escapes storage: " + str(path))
        if path.is_symlink():
            raise RuntimeError("Refusing symlink: " + str(path))
        if path.is_relative_to(self.game):
            if self.game.is_symlink():
                raise RuntimeError("Refusing symlinked Hades directory")
            relative = path.relative_to(self.game)
            for part in relative.parents:
                if (self.game / part).is_symlink():
                    raise RuntimeError("Refusing symlinked game data path: " + str(path))

    def save(self):
        atomic_write(self.manifest, json.dumps(self.state, indent=2) + "\n", 0o600)

    def move_old(self, path):
        if not path.exists():
            return
        self.safe_path(path)
        if not path.is_file():
            raise RuntimeError("Expected regular file: " + str(path))
        dest = self.backup / "files" / str(len(self.state["moved"])) / path.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Record the intent before any move. Same-filesystem rename is atomic.
        self.state["moved"].append([str(path), str(dest)])
        self.save()
        path.replace(dest)
        sync_directory(path.parent)
        sync_directory(dest.parent)

    def record_create(self, path):
        self.safe_path(path)
        self.state["created"].append(str(path))
        self.save()

    def write_new(self, path, contents, executable=False):
        self.safe_path(path)
        if path.exists():
            raise RuntimeError("Refusing overwrite: " + str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        self.record_create(path)
        atomic_write(path, contents, 0o755 if executable else 0o644)

    def apply(self):
        self.backup.mkdir(parents=True, mode=0o700)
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
            sync_directory(self.game)
            for p in self.cleanup:
                self.move_old(p)
            self.write_new(self.game / "run-h700.sh", self.inner, True)
            self.write_new(self.game / "h700-safe-run.sh", RUNNER, True)
            self.write_new(self.game / "hd.h700.cfg", self.cfg)
            self.write_new(self.ports / "Hades.sh", SAFE, True)
            for p, content in self.metadata.items():
                self.write_new(p, content)
            self.state["installed_gamelists"] = {str(p): digest_file(p) for p in self.gamelists()
                                                if p in self.metadata}
            self.state["status"] = "applied"
            self.save()
            print("APPLIED. Test one launch before removing the rollback backup. Game assets and player saves remain in place.")
        except BaseException:
            print("Apply failed; attempting rollback.", file=sys.stderr)
            self.rollback()
            raise

    def read_state(self):
        self.safe_path(self.backup)
        self.safe_path(self.manifest)
        if not self.manifest.is_file():
            raise RuntimeError("No rollback manifest found")
        state = json.loads(self.manifest.read_text())
        allowed_moves = self.mutable_files()
        allowed_creates = allowed_moves | {self.runtime, self.stage,
                                         self.game / "run-h700.sh", self.game / "h700-safe-run.sh"}
        if state.get("status") not in ("in-progress", "applied", "rolling-back"):
            raise RuntimeError("Unexpected rollback manifest state")
        for name in state["created"]:
            p = Path(name)
            if p not in allowed_creates:
                raise RuntimeError("Unexpected created path in manifest: " + str(p))
            self.safe_path(p)
        for index, (src, dst) in enumerate(state["moved"]):
            src, dst = Path(src), Path(dst)
            if src not in allowed_moves or dst != self.backup / "files" / str(index) / src.name:
                raise RuntimeError("Unexpected backup path in manifest")
            self.safe_path(src)
            self.safe_path(dst)
        if any(Path(name) not in self.gamelists() for name in state.get("installed_gamelists", {})):
            raise RuntimeError("Unexpected gamelist path in manifest")
        return state

    def preserve_changed_gamelists(self):
        # EmulationStation can update play counts or other entries during a
        # smoke test. Keep any changed XML before restoring the original.
        for i, (name, digest) in enumerate(self.state.get("installed_gamelists", {}).items()):
            p = Path(name)
            self.safe_path(p)
            if p.is_file() and digest_file(p) != digest:
                folder = Path(tempfile.mkdtemp(prefix="hades-h700-gamelist-recovery-", dir=self.cache))
                shutil.copy2(p, folder / f"gamelist-{i}.xml")
                print("Changed gamelist retained for manual recovery:", folder)

    def rollback(self):
        self.state = self.read_state()
        if self.state["status"] == "applied":
            self.preserve_changed_gamelists()
        self.state["status"] = "rolling-back"
        self.save()
        # Persist progress before moving original files back. Retrying an
        # interrupted rollback never deletes a previously restored original.
        while self.state["created"]:
            p = Path(self.state["created"][-1])
            if p.is_dir():
                if p not in (self.runtime, self.stage):
                    raise RuntimeError("Refusing to remove unknown directory: " + str(p))
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
            self.state["created"].pop()
            self.save()
        while self.state["moved"]:
            src, dst = map(Path, self.state["moved"][-1])
            if dst.exists():
                if src.exists():
                    raise RuntimeError("Rollback conflict: " + str(src))
                src.parent.mkdir(parents=True, exist_ok=True)
                dst.replace(src)
                sync_directory(src.parent)
            elif not src.exists():
                raise RuntimeError("Both source and backup are missing: " + str(src))
            self.state["moved"].pop()
            self.save()
        shutil.rmtree(self.backup)
        print("ROLLBACK COMPLETE. Original files restored.")

    def purge(self):
        state = self.read_state()
        if state.get("status") != "applied" or not self.runtime.is_dir() or not (self.ports / "Hades.sh").is_file():
            raise RuntimeError("Final installation not confirmed; refusing purge")
        shutil.rmtree(self.backup)
        print("FINISHED. Rollback files removed; installed runtime retained.")


MIRROR = "https://deb.debian.org/debian/"
PACKAGES = [
    ("pool/main/m/mesa/mesa-vulkan-drivers_26.3.3-1_arm64.deb",
     "5324b672e27e8abfb31986f0c7f9cfa9b30b63a28b62ca79d45bea6d910b6c67",
     {"libvulkan_panfrost.so":"libvulkan_panfrost.so","panfrost_icd.json":"panfrost_icd.json"}),
    ("pool/main/libd/libdisplay-info/libdisplay-info3_0.3.0-1+b1_arm64.deb",
     "96ada7f7f0cd50abd3bc506d8626b8ac421efa3d53413eaba1837807fcfafa42",
     {"libdisplay-info.so.0.3.0":"libdisplay-info.so.3"}),
    ("pool/main/v/vulkan-loader/libvulkan1_1.4.309.0-1_arm64.deb",
     "f5f576d8b9e5703702a9f3254c8c5d130bef17da9db4aecd46ba86cec7a08930",
     {"libvulkan.so.1.4.309":"libvulkan.so.1"}),
    ("pool/main/libb/libbsd/libbsd0_0.12.2-2_arm64.deb",
     "6827c1b3ad8dcbf3478803f9150359433e3376a3bde01c4503888a22eb3924e3",
     {"libbsd.so.0*":"libbsd.so.0"}),
    ("pool/main/libm/libmd/libmd0_1.1.0-2+b1_arm64.deb",
     "772e86842fd3fa1816a0cfee4833a73996aaa550461491543b886b9c8f999052",
     {"libmd.so.0*":"libmd.so.0"}),
]
LIBS = ["libvulkan_panfrost.so","libdisplay-info.so.3","libvulkan.so.1","libbsd.so.0","libmd.so.0"]

# Standalone launcher using the tested H700 configuration.
# The public installer has not itself been tested on a second physical H700.
INNER = r'''#!/bin/bash
DIR=/storage/roms/ports/hades
RUNTIME="$DIR/runtime-h700"
cd "$DIR" || exit 1
exec > "$DIR/rocknix-h700.log" 2>&1
echo "=== Hades H700 compatibility integration ==="
date
free -m
export LD_LIBRARY_PATH="$RUNTIME${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
unset VK_ADD_DRIVER_FILES VK_LOADER_DRIVERS_SELECT VK_LOADER_DRIVERS_DISABLE
export VK_DRIVER_FILES="$RUNTIME/panfrost_icd.json"
export VK_ICD_FILENAMES="$VK_DRIVER_FILES"
export SDL_VULKAN_LIBRARY="$RUNTIME/libvulkan.so.1"
export PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1
export SDL_GAMECONTROLLER_USE_BUTTON_LABELS=0
./hdloader -c hd.h700.cfg
rc=$?
echo "hdloader exited: $rc"
exit "$rc"
'''

def config_values(text):
    values = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k in values:
            raise RuntimeError("Duplicate config key: " + k)
        values[k] = v.strip()
    return values

def update_values(text, changes):
    config_values(text)
    for key, value in changes.items():
        pattern = r"(?m)^[ \t]*" + re.escape(key) + r"[ \t]*=.*$"
        text, count = re.subn(pattern, lambda _: key + "=" + value, text)
        if not count:
            text = text.rstrip() + "\n" + key + "=" + value + "\n"
    return text

def local_content(game, value):
    if not value:
        raise RuntimeError("Missing loader configuration path")
    path = (game / value).resolve()
    if path == game.resolve() or not path.is_relative_to(game.resolve()):
        raise RuntimeError("File must be inside existing game folder: " + value)
    if not path.is_file():
        raise RuntimeError("Required local file missing: " + str(path))
    return path

def extract_deb(raw, targets, destination):
    """Extract only exact/prefix allowlisted regular files, never arbitrary paths."""
    if not raw.startswith(b"!<arch>\n"):
        raise RuntimeError("Invalid Debian ar header")
    pos=8
    found=set()
    while pos+60 <= len(raw):
        header=raw[pos:pos+60]
        if header[58:60]!=b"`\n":
            raise RuntimeError("Invalid ar member")
        name=header[:16].decode("ascii").strip().rstrip("/")
        size=int(header[48:58].decode("ascii").strip())
        pos+=60
        if size<0 or pos+size>len(raw): raise RuntimeError("Invalid ar member size")
        if name.startswith("data.tar"):
            with tarfile.open(fileobj=io.BytesIO(raw[pos:pos+size]), mode="r|*") as tar:
                for member in tar:
                    if not member.isfile(): continue
                    basename=Path(member.name).name
                    for match, target in targets.items():
                        if (basename.startswith(match[:-1]) if match.endswith("*") else basename==match):
                            if target in found: continue
                            out=destination/target
                            with tar.extractfile(member) as src, out.open("wb") as dst:
                                shutil.copyfileobj(src,dst,1024*1024)
                            out.chmod(0o755 if target!="panfrost_icd.json" else 0o644)
                            found.add(target)
                    if found==set(targets.values()): break
            break
        pos+=size+(size%2)
    if found!=set(targets.values()):
        raise RuntimeError("Package missing expected files: "+str(set(targets.values())-found))

def runtime_files(destination, packages_dir=None):
    destination.mkdir(parents=True,exist_ok=True)
    for path,digest,targets in PACKAGES:
        filename=path.rsplit("/",1)[-1]
        package=(packages_dir/filename) if packages_dir else (destination/filename)
        if not packages_dir:
            print("Preparing public runtime:",filename,flush=True)
            subprocess.run(["curl","-4","-fL","--retry","2","--connect-timeout","15","--max-time","180",
                            "-o",str(package),MIRROR+path],check=True)
        raw=package.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:
            raise RuntimeError("SHA-256 verification failed: "+filename)
        extract_deb(raw,targets,destination)
        if not packages_dir: package.unlink()
    icd=json.loads((destination/"panfrost_icd.json").read_text())
    icd["ICD"]["library_path"]=str(destination/"libvulkan_panfrost.so")
    (destination/"panfrost_icd.json").write_text(json.dumps(icd,indent=2))
    return icd

PROBE = r'''
import ctypes as c
vk=c.CDLL("libvulkan.so.1")
class Info(c.Structure):
    _fields_=[("sType",c.c_uint32),("pNext",c.c_void_p),("flags",c.c_uint32),
      ("pApplicationInfo",c.c_void_p),("enabledLayerCount",c.c_uint32),
      ("ppEnabledLayerNames",c.c_void_p),("enabledExtensionCount",c.c_uint32),
      ("ppEnabledExtensionNames",c.c_void_p)]
info=Info(); info.sType=1; instance=c.c_void_p()
vk.vkCreateInstance.argtypes=[c.POINTER(Info),c.c_void_p,c.POINTER(c.c_void_p)]
rc=vk.vkCreateInstance(c.byref(info),None,c.byref(instance))
if rc: raise SystemExit("Vulkan instance creation failed: "+str(rc))
vk.vkEnumeratePhysicalDevices.argtypes=[c.c_void_p,c.POINTER(c.c_uint32),c.c_void_p]
vk.vkGetPhysicalDeviceProperties.argtypes=[c.c_void_p,c.c_void_p]
vk.vkGetPhysicalDeviceProperties.restype=None
vk.vkDestroyInstance.argtypes=[c.c_void_p,c.c_void_p]
vk.vkDestroyInstance.restype=None
ok=False
try:
    n=c.c_uint32()
    if vk.vkEnumeratePhysicalDevices(instance,c.byref(n),None)!=0 or not n.value:
        raise SystemExit("No Vulkan GPU")
    gpus=(c.c_void_p*n.value)()
    if vk.vkEnumeratePhysicalDevices(instance,c.byref(n),gpus)!=0:
        raise SystemExit("Vulkan GPU enumeration failed")
    for gpu in gpus:
        b=c.create_string_buffer(4096)
        vk.vkGetPhysicalDeviceProperties(gpu,b)
        v=c.c_uint32.from_buffer(b).value
        name=b.raw[20:276].split(b"\0")[0].decode()
        major=(v>>22)&127; minor=(v>>12)&1023
        print("Vulkan GPU:",name,f"{major}.{minor}.{v&4095}",flush=True)
        if "mali-g31" in name.lower() and (major,minor)>=(1,3): ok=True
finally:
    vk.vkDestroyInstance(instance,None)
if not ok: raise SystemExit("Expected Mali-G31 Vulkan 1.3 device not found")
'''

def probe(runtime):
    env=dict(os.environ, LD_LIBRARY_PATH=str(runtime),
             VK_DRIVER_FILES=str(runtime/"panfrost_icd.json"),
             VK_ICD_FILENAMES=str(runtime/"panfrost_icd.json"),
             PAN_I_WANT_A_BROKEN_VULKAN_DRIVER="1")
    for key in ("VK_ADD_DRIVER_FILES", "VK_LOADER_DRIVERS_SELECT", "VK_LOADER_DRIVERS_DISABLE"):
        env.pop(key, None)
    subprocess.run([sys.executable,"-c",PROBE],env=env,check=True,timeout=30)

def assert_device():
    if os.uname().machine!="aarch64":
        raise RuntimeError("Only ARM64 H700 ROCKNIX is targeted.")
    texts=[]
    for p in (Path("/proc/device-tree/model"),Path("/proc/device-tree/compatible")):
        if p.is_file(): texts.append(p.read_bytes().decode(errors="replace"))
    model=re.sub(r"[^a-z0-9]","","".join(texts).lower())
    if "rg35xxpro" not in model:
        raise RuntimeError("This release targets the RG35XX Pro only. Other devices are untested.")
    if "rocknix" not in Path("/etc/os-release").read_text().lower():
        raise RuntimeError("ROCKNIX not detected. Other firmware is unsupported.")

class PublicInstaller(InstallTransaction):
    def preflight(self):
        if self.backup.exists() or self.runtime.exists() or self.stage.exists() or (self.game/"run-h700.sh").exists():
            raise RuntimeError("Existing integration/rollback detected. This installer is for a new integration; do not reinstall a finalized copy.")
        if any((self.ports/name).exists() for name in ("Hades H700.sh","Hades H700 Safe.sh")):
            raise RuntimeError("Nonstandard Hades test launchers detected. Start with an unmodified compatible loader installation.")
        for path in (self.game, self.cache, self.backup, self.runtime, self.stage,
                     self.game/"run-h700.sh", self.game/"h700-safe-run.sh", *self.mutable_files()):
            self.safe_path(path)
        for name in ("run-h700.sh", "h700-safe-run.sh"):
            if (self.game/name).exists():
                raise RuntimeError("Existing integration helper found: " + name)
        cfg_path=self.game/"hd.cfg"
        if not cfg_path.is_file() or not (self.game/"hdloader").is_file():
            raise RuntimeError("Copy your own authorized compatible hdloader installation into roms/ports/hades first (hdloader and hd.cfg required).")
        if not os.access(self.game/"hdloader",os.X_OK):
            # A Windows transfer may have removed execute mode. Avoid changing it silently.
            raise RuntimeError("Local hdloader is not executable. Use your loader's own installation procedure first.")
        original=cfg_path.read_text()
        values=config_values(original)
        self.safe_path(cfg_path)
        self.safe_path(self.game/"hdloader")
        require_arm64_elf(self.game/"hdloader", "hdloader")
        lib = local_content(self.game,values.get("libhades_so"))
        require_arm64_elf(lib, "libhades_so")
        apk = local_content(self.game,values.get("apk"))
        if not zipfile.is_zipfile(apk):
            raise RuntimeError("Configured APK is not a readable ZIP/APK file.")
        if values.get("files")!="files" or values.get("filemap")!="eb58c":
            raise RuntimeError("Loader configuration differs from the tested installation (files/filemap). Use the compatible loader/configuration; no guesses will be made.")
        mod=self.game/"Mods/TexturasMetade"
        active=mod/"modfile.txt"; inactive=mod/"modfile.txt.off"
        if not (active.is_file() or inactive.is_file()):
            raise RuntimeError("Existing complete TexturasMetade lightweight textures required. This installer does not generate or distribute game assets.")
        size=sum(p.stat().st_size for p in mod.rglob("*") if p.is_file() and p.name not in ("modfile.txt","modfile.txt.off"))
        if size<1024*1024:
            raise RuntimeError("Lightweight texture directory appears incomplete; not enough local texture data.")
        self.cfg=update_values(original,{"width":"512","height":"288","wsi":"fake","texhalf":"1",
            "vkblock":"32","pin":"1","refresh":"60","logfile":"game-h700.log"})
        self.inner=INNER
        for t in (SAFE,RUNNER,self.inner): bash_check(t)
        self.cover=next(("./"+p for p in ["Hades.png","hades/hades-cover.png"] if (self.ports/p).is_file()),None)
        lists=self.gamelists()
        self.metadata={p:parse_metadata(p,self.cover) for p in ([p for p in lists if p.is_file()] or lists[:1])}
        prefs=self.game/"files/Library/Preferences/hades-port.cfg"
        prefs_text=prefs.read_text() if prefs.is_file() else ""
        self.metadata[prefs]=update_values(prefs_text,{"fps":"30","res":"100","lower":"0"})
        if not active.exists():
            self.metadata[active]=inactive.read_bytes()
        self.cleanup=[self.ports/"Hades.sh", self.game/"hd.h700.cfg"]
        self.cleanup += list(self.metadata)
        self.cleanup=list(dict.fromkeys(self.cleanup))
        # Atomic backup renames need a single filesystem. This release targets
        # the tested internal-storage layout, not arbitrary external drives.
        for path in [self.game, self.cache, *self.cleanup]:
            existing = path
            while not existing.exists():
                existing = existing.parent
            if existing.stat().st_dev != self.storage.stat().st_dev:
                raise RuntimeError("Different storage filesystem; use internal ROCKNIX storage for this release: " + str(path))
        if shutil.disk_usage(self.storage).free < 256 * 1024 * 1024:
            raise RuntimeError("Keep at least 256 MiB free after copying the local game/loader files.")
        for path in self.cleanup:
            if path.exists() and not path.is_file():
                raise RuntimeError("Expected regular file: " + str(path))
        print("Prerequisites present. Expected local files and ARM64 headers found; gameplay compatibility still requires testing.")
        print("Will install 512x288 H700 profile, private graphics runtime, one launcher and metadata.")
        print("Existing game files and saves are retained. Rollback directory:",self.backup)
        if not self.cover: print("No local cover found. No art will be downloaded.")
    def install(self, packages_dir=None):
        self.preflight()
        self.cache.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="hades-h700-runtime-",dir=self.cache) as d:
            directory=Path(d)
            icd=runtime_files(directory,packages_dir)
            probe(directory)
            assert_game_closed()
            was_running=subprocess.run(["systemctl","is-active","--quiet","essway.service"]).returncode==0
            if was_running: subprocess.run(["systemctl","stop","essway.service"],check=True)
            try:
                self.preflight()
                self.libs={name:directory/name for name in LIBS}
                self.icd=icd
                self.icd["ICD"]["library_path"]="/storage/roms/ports/hades/runtime-h700/libvulkan_panfrost.so"
                # Retain these local save paths even if rollback is needed.
                save_dir = self.game/"files/Documents/Hades/Supergiant Games/Hades/HadesPortPlayer"
                self.safe_path(save_dir)
                save_dir.mkdir(parents=True,exist_ok=True)
                self.apply()
            finally:
                if was_running: subprocess.run(["systemctl","start","essway.service"],check=True)

def assert_game_closed():
    status = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value",
                             "hades-h700-safe.service"], text=True, capture_output=True)
    if (status.returncode == 0 and status.stdout.strip() not in ("inactive", "failed", "")):
        raise RuntimeError("Quit Hades before changing the installation.")
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (proc/"comm").read_text().strip() == "hdloader":
                raise RuntimeError("hdloader is running. Quit the game before continuing.")
        except (OSError, UnicodeError):
            continue


@contextmanager
def operation_lock(cache):
    cache.mkdir(parents=True, exist_ok=True)
    p = cache/"hades-h700-install.lock"
    fd = os.open(p, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise RuntimeError("Another installer operation is active. Wait and retry.") from e
        yield
    finally:
        os.close(fd)


def check_platform_tools(offline=False):
    required = ["bash", "systemctl", "systemd-run", "ldd", "zramctl", "mkswap", "swapon", "modprobe"]
    if not offline:
        required.append("curl")
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        raise RuntimeError("Required ROCKNIX tools unavailable: " + ", ".join(missing))
    controllers = Path("/sys/fs/cgroup/cgroup.controllers")
    if not controllers.is_file() or "memory" not in controllers.read_text().split():
        raise RuntimeError("Required cgroup v2 memory controller unavailable.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--install",action="store_true")
    group.add_argument("--rollback",action="store_true")
    group.add_argument("--finish",action="store_true",help="Purge rollback files only after a successful gameplay/exit check")
    parser.add_argument("--packages-dir",type=Path,help="Offline directory containing the five pinned .deb packages")
    args=parser.parse_args()
    if os.geteuid()!=0:
        raise RuntimeError("Run from the ROCKNIX root SSH session.")
    assert_device()
    f=PublicInstaller()
    assert_game_closed()
    if args.packages_dir is not None and not args.install:
        parser.error("--packages-dir requires --install")
    if not (args.install or args.finish or args.rollback):
        check_platform_tools()
        f.preflight()
        print("DRY RUN ONLY. No integration files changed. Run --install when ready.")
        return
    f.safe_path(f.cache)
    with operation_lock(f.cache):
        assert_game_closed()
        if args.install:
            check_platform_tools(offline=args.packages_dir is not None)
            f.install(args.packages_dir)
            print("Next: launch Hades from Ports, check gameplay, quit with Select+Start, then run --finish.")
        elif args.finish:
            f.purge()
        elif args.rollback:
            active=subprocess.run(["systemctl","is-active","--quiet","essway.service"]).returncode==0
            if active: subprocess.run(["systemctl","stop","essway.service"],check=True)
            try: f.rollback()
            finally:
                if active: subprocess.run(["systemctl","start","essway.service"],check=True)

if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:",e,file=sys.stderr)
        sys.exit(1)

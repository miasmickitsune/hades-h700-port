#!/usr/bin/env python3
"""Reproduce the H700 integration using local, authorized, compatible loader/game files.
Only checksum-pinned public graphics/runtime packages are downloaded.
"""
import argparse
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

from finalize_hades import Finalizer, SAFE, RUNNER, bash_check, parse_metadata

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

# Clean, standalone form of the final tested launcher settings.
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

class PublicInstaller(Finalizer):
    def __init__(self, storage=Path("/storage")):
        super().__init__(storage)
        self.backup=self.cache/"hades-h700-install-rollback"
        self.manifest=self.backup/"manifest.json"
    def preflight(self):
        if self.backup.exists() or self.runtime.exists() or self.stage.exists() or (self.game/"run-h700.sh").exists():
            raise RuntimeError("Existing integration/rollback detected. This installer is for a new integration; do not reinstall a finalized copy.")
        if any((self.ports/name).exists() for name in ("Hades H700.sh","Hades H700 Safe.sh")):
            raise RuntimeError("Existing earlier H700 experiment detected; use finalize_hades.py for that installation instead.")
        cfg_path=self.game/"hd.cfg"
        if not cfg_path.is_file() or not (self.game/"hdloader").is_file():
            raise RuntimeError("Copy your own authorized compatible hdloader installation into roms/ports/hades first (hdloader and hd.cfg required).")
        if not os.access(self.game/"hdloader",os.X_OK):
            # A Windows transfer may have removed execute mode. Avoid changing it silently.
            raise RuntimeError("Local hdloader is not executable. Use your loader's own installation procedure first.")
        original=cfg_path.read_text()
        values=config_values(original)
        local_content(self.game,values.get("libhades_so"))
        local_content(self.game,values.get("apk"))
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
        lists=[self.ports/"gamelist.xml",self.storage/".config/emulationstation/gamelists/ports/gamelist.xml",self.storage/".emulationstation/gamelists/ports/gamelist.xml"]
        self.metadata={p:parse_metadata(p,self.cover) for p in ([p for p in lists if p.is_file()] or lists[:1])}
        prefs=self.game/"files/Library/Preferences/hades-port.cfg"
        prefs_text=prefs.read_text() if prefs.is_file() else ""
        self.metadata[prefs]=update_values(prefs_text,{"fps":"30","res":"100","lower":"0"})
        if not active.exists():
            self.metadata[active]=inactive.read_bytes()
        self.cleanup=[self.ports/"Hades.sh", self.game/"hd.h700.cfg"]
        self.cleanup += list(self.metadata)
        self.cleanup=list(dict.fromkeys(self.cleanup))
        print("Prerequisites present. Local compatible loader, game files and texture mod found.")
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
            was_running=subprocess.run(["systemctl","is-active","--quiet","essway.service"]).returncode==0
            if was_running: subprocess.run(["systemctl","stop","essway.service"],check=True)
            try:
                self.preflight()
                self.libs={name:directory/name for name in LIBS}
                self.icd=icd
                self.icd["ICD"]["library_path"]="/storage/roms/ports/hades/runtime-h700/libvulkan_panfrost.so"
                # Retain these local save paths even if rollback is needed.
                (self.game/"files/Documents/Hades/Supergiant Games/Hades/HadesPortPlayer").mkdir(parents=True,exist_ok=True)
                self.apply()
            finally:
                if was_running: subprocess.run(["systemctl","start","essway.service"],check=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--install",action="store_true")
    group.add_argument("--rollback",action="store_true")
    group.add_argument("--finish",action="store_true",help="Purge rollback files only after a successful gameplay/exit check")
    parser.add_argument("--packages-dir",type=Path,help="Offline directory containing the five pinned .deb packages")
    args=parser.parse_args()
    assert_device()
    f=PublicInstaller()
    if os.geteuid()!=0: raise RuntimeError("Run from the ROCKNIX root SSH session.")
    if subprocess.run(["systemctl","is-active","--quiet","hades-h700-safe.service"]).returncode==0:
        raise RuntimeError("Quit Hades before changing the installation.")
    if args.install:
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
    else:
        f.preflight()
        print("DRY RUN ONLY. No changes made. Run --install when ready.")
if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:",e,file=sys.stderr)
        sys.exit(1)

# Hades for H700 / ROCKNIX

**Unofficial compatibility integration · Experimental release v0.2 · ARM64 Linux**

An independent, AI-assisted compatibility integration that runs Hades on the Anbernic RG35XX Pro with ROCKNIX. It adapts an existing third-party loader to the Allwinner H700 platform through a private graphics runtime, a handheld-specific launch configuration, and memory-management safeguards.

The game starts, reaches gameplay, and exits through the original loader's controller shortcut on the tested device. This is a **working experimental port integration**, not a complete engine port, an official release, or a standalone game installer. Version 0.2 adds a guided installer for a compatible local loader installation; that new installer has not yet been tested on physical hardware.

> **Performance:** The selected 512×288 configuration averaged 16.9 FPS across the final 11 reported gameplay samples (12.8–18.7 FPS). The target of a stable 20 FPS was not reached. Neither full-speed gameplay nor long-session stability is guaranteed.

## Compatibility

| Component | Tested configuration |
| :-- | :-- |
| Handheld | Anbernic RG35XX Pro |
| SoC / GPU | Allwinner H700 / Mali-G31 MC1 |
| Architecture | AArch64 |
| Available RAM | 975 MiB reported by Linux |
| Firmware | ROCKNIX 20261201 (official) |
| Kernel | Linux 7.2.0 |
| Display | 640×480, 60 Hz |
| Internal resolution | 512×288, 16:9 letterboxed |
| Graphics stack | Mesa PanVK 26.3.3 (experimental), Vulkan 1.3.363 reported |
| Presentation | Fake WSI via SDL/OpenGL |
| Exit shortcut | Select + Start |

Only this hardware and firmware configuration were tested. Compatibility with other H700 handhelds or firmware releases is unverified.

## Integration highlights

- **Private Vulkan runtime:** game-local Mesa PanVK, Vulkan loader and supporting libraries; no firmware graphics-library replacement.
- **Memory safeguards:** automatic 512 MiB LZ4 ZRAM, systemd cgroup limits and a low-memory exit guard to reduce the likelihood of system-wide memory exhaustion.
- **Handheld presentation:** selected 16:9 render resolution preserves the menu layout; 4:3 direct presentation was rejected because it cropped the menu.
- **Single-launcher deployment:** consolidated launch scripts and runtime files, EmulationStation metadata, local cover reuse and reversible cleanup.
- **Normal-length sessions:** removed the temporary three-minute test timeout while retaining memory safeguards and frontend restoration.

## Performance evaluation

The table below reports the final 11 presented-frame FPS samples per configuration from device logs using Mesa 26.3.3. Each run involved gameplay, but scene, temperature, timing and input conditions were not controlled. These values are indicative observations rather than matched benchmarks.

| Render path | Resolution | Mean FPS | Observed range | Assessment |
| :-- | --: | --: | --: | :-- |
| Direct Vulkan | 640×480 | 13.4 | 10.7–17.4 | Cropped menu |
| Fake WSI | 640×360 | 15.1 | 13.2–16.5 | Sharper image |
| **Fake WSI** | **512×288** | **16.9** | **12.8–18.7** | **Selected compromise** |
| Fake WSI | 480×270 | 15.6 | 12.4–22.6 | Poor text readability |

The early menu could approach 30 FPS, but that is not representative of gameplay. Lowering the resolution beyond 512×288 reduced readability without providing a sustained performance improvement. Camera zoom and a consistent 20 FPS remain unresolved.

## Install (Windows 10/11)

**If you already finalized the H700 experiment, do not reinstall.** This installer is for a new integration.

### Requirements

- RG35XX Pro running ROCKNIX, with working storage, sufficient free space, SSH enabled and the handheld and PC connected to the same network.
- Windows OpenSSH Client (`ssh.exe` and `scp.exe`). Install the optional OpenSSH Client in Windows Settings if absent. No administrator shell, WinSCP or mapped drive is normally necessary.
- On the handheld, an independently obtained, authorized, compatible **ARM64 hdloader installation**, with its own game material and the existing half-texture mod. The PC copy of Hades alone is not sufficient. No game, upstream loader, or texture archive is downloaded or distributed by this project.
- The installer expects this layout (the APK filename is whatever your compatible `hd.cfg` specifies):

```text
/storage/roms/ports/
├── Hades.sh                       # existing upstream launcher, if supplied
├── Hades.png                      # optional, locally supplied cover
└── hades/
    ├── hdloader                  # executable ARM64 loader
    ├── hd.cfg                    # compatible original loader configuration
    ├── lib/libhades.so           # local library specified in hd.cfg
    ├── (authorized game APK)      # path specified in hd.cfg
    ├── Mods/
    │   └── TexturasMetade/        # complete, locally supplied half-texture mod
    │       ├── modfile.txt        # or modfile.txt.off
    │       └── ...
    └── files/                    # existing data and saves, if present
```

Use your loader's authorized setup instructions to prepare these prerequisites. The original config must address the local content through `apk=` and `libhades_so=`, with `files=files` and `filemap=eb58c`. If a different loader uses a different format, this release refuses the installation rather than guessing.

### Guided installation

1. Download the release ZIP and extract it on your PC. Close any games and make sure the prerequisites above are in the handheld's Ports directory.
2. Open ROCKNIX network settings and note the handheld's current IPv4 address.
3. Double-click **Install-Hades-H700.cmd**, select **4** to check prerequisites without installing, and supply the IP. Accept the SSH host fingerprint only if it is your own device. Enter your ROCKNIX root SSH password when prompted. The script never stores passwords.
4. Run it again and select **1** to install. Type `INSTALL` to approve. The script transfers only the two setup scripts, downloads five checksum-pinned public Debian runtime packages, checks the detected Mali-G31 GPU and Vulkan 1.3, and creates the private launch profile and metadata. Multiple SSH password prompts are normal. Do not interrupt installation.
5. Open **Ports > Hades** on the handheld. Test gameplay, then quit using **Select + Start**. If the entry is not visible, refresh your game list.
6. If successful, open the installer again, select **2**, and type `FINISH` to remove the rollback copy and helper scripts. If it fails, choose **3** instead and type `ROLLBACK` to restore the original launcher and configuration.

The CMD wrapper uses a process-only PowerShell execution-policy override to start the supplied readable script; it does not change Windows' permanent execution policy. Review the source if you prefer to run it manually.

The new installer is an **experimental reproduction** of the known working configuration. It targets only the documented device and does not guarantee that an arbitrary loader or future ROCKNIX build will work. The five runtime packages must remain available at their pinned URLs or be provided offline with matching SHA-256 digests.

### Manual installation (Linux/macOS or SSH)

Copy `install_h700.py` and `finalize_hades.py` together into a dedicated directory on the device, then run the following from that directory as the ROCKNIX root user:

```bash
python3 -B install_h700.py
python3 -B install_h700.py --install
```

For offline runtime preparation, supply a directory containing the five exact packages listed in [Runtime provenance](docs/RUNTIME.md):

```bash
python3 -B install_h700.py --install --packages-dir /path/to/debs
```

After the gameplay/exit check, run `python3 -B install_h700.py --finish` to purge the backup, or `python3 -B install_h700.py --rollback` to restore the original installation. Do not purge if the test fails.

### Result

One top-level `Hades.sh` appears in Ports. Game-local `runtime-h700/`, `hd.h700.cfg`, and helper scripts live under the existing `hades/` directory. Existing game files, other ports and player saves are retained; the installer enables the existing half-texture mod and sets Hades preferences to the tested profile. It reuses locally provided art and writes EmulationStation metadata without downloading copyrighted covers. The runtime is never installed system-wide.

### Legacy experiment migration

The separately included `finalize_hades.py` is the original tool for consolidating the prior H700 test setup. See [Legacy migration](docs/LEGACY-MIGRATION.md). It is not needed for a new integration and must not be run on an already finalized installation.

## Troubleshooting

| Symptom | What to do |
| :-- | :-- |
| Prerequisite check fails | Read the stated missing file or incompatible configuration; obtain the correct authorized loader and game files independently. |
| Runtime download/checksum error | Retry after checking network connectivity, or use the exact verified offline packages. Never bypass checksum checks. |
| GPU probe fails | Stop. This firmware/GPU configuration is not compatible with the pinned runtime. |
| Black screen or crash | Keep the rollback, quit with Select + Start if responsive, and inspect `hades/rocknix-h700.log` and `hades/h700-memory.log`. Roll back if needed. |
| Slow gameplay | Expected on this hardware. The final profile favors menu geometry and readable text over the lowest possible resolution. Stable 20 FPS was not achieved. |
| SSH connection fails | Confirm the current IP, SSH setting, root password and local network. Do not disable Windows SMB or SSH security to make the installer work. |

Avoid repeatedly forcing power off if the device hangs; a low-memory exit guard reduces the chance of system-wide exhaustion but cannot prevent every GPU or kernel hang.

## Repository contents

```text
.
├── Install-Hades-H700.cmd    # Double-click Windows menu
├── Install-Hades-H700.ps1    # Guided SSH setup
├── install_h700.py          # New integration installer, pinned runtime downloads
├── finalize_hades.py        # Original migration and shared transactional tools
├── project.json             # Project/test metadata
├── docs/                    # Experiments, runtime provenance, legacy migration
├── tests/                   # Automated mock-filesystem tests
├── .github/workflows/ci.yml # GitHub Actions tests
├── LICENSE
└── LICENSE-NOTES.md
```

## Verification

- **Physical device:** deployment applied successfully; Hades launched and ran; Select + Start exited correctly; final purge succeeded; one `Hades.sh` remained.
- **Automated tests:** eleven automated tests passed, covering original migration, installer prerequisites, pinned-package extraction/checksum verification, application, rollback and purge. The tests do not emulate the GPU or validate gameplay.
- **Not validated:** extended gameplay sessions, stable 20 FPS, every game area, other devices, or the new v0.2 guided installer on physical hardware. The Windows wrapper was source-reviewed, not executed on a Windows machine.

Run the local tests with:

```bash
python3 -m unittest discover -s tests -v
```

For the complete development record, see [Experiment log](docs/EXPERIMENTS.md). For graphics library versions, source packages and SHA-256 checksums, see [Runtime provenance](docs/RUNTIME.md).

## Acknowledgements and licensing

Hades was developed and published by [Supergiant Games](https://www.supergiantgames.com/games/hades/). This project is independent of Supergiant Games, ROCKNIX, PortMaster, and the original community loader authors; it makes no claim of authorship of the game or the upstream loader.

The integration builds on a separately supplied third-party hdloader based on gmloader-next, as described in the loader's bundled documentation, alongside public upstream projects including [Mesa / PanVK](https://docs.mesa3d.org/drivers/panfrost.html), [ROCKNIX](https://rocknix.org/), and [Debian](https://www.debian.org/). See [Mesa 26.3.0 release notes](https://docs.mesa3d.org/relnotes/26.3.0.html) for the experimental Bifrost Vulkan 1.3 work.

The H700-specific launcher integration, migration tooling, and documentation were developed with AI assistance and validated against results reported by the handheld's user. No commercial game content or rights to upstream components are distributed. The original integration scripts, tests and documentation are offered under the [MIT license](LICENSE); see [licensing notes](LICENSE-NOTES.md) for its limited scope.

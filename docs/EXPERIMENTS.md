# Experiment log

## Device and context

Anbernic RG35XX Pro, Allwinner H700 (4 Cortex-A53 cores), Mali-G31 MC1 GPU, 975 MiB reported memory, 640×480 display. ROCKNIX official 20261201, kernel 7.2.0, architecture aarch64, glibc 2.44 as reported on the device. No firmware modification was part of the Hades experiment. The results are from this specific handheld only.

The tested port was identified as the Hades v1.0 catalog entry in R36S Port Hub. The existing third-party port bundle provided an ARM64 hdloader, local game data, texture tools and mods; the third-party loader is not code produced by this project. The installation originally targeted a different handheld/firmware and cannot be represented as an official or supported H700 port.

## What changed and why

1. Original launcher showed a black screen: an off-screen terminal dialog was waiting for input. A local H700 launcher was used instead.
2. ROCKNIX had Panfrost OpenGL but lacked a usable Vulkan loader/ICD. Extracted verified ARM64 graphics libraries privately, leaving the system partition unchanged.
3. Mesa 26.1.6 reported Vulkan 1.0.354. The existing loader's fake WSI fallback reached gameplay, but the direct path needed Vulkan 1.1.
4. Reused the existing half-texture mod and `texhalf=1`, `vkblock=32`, `filemap=eb58c`, `pin=1`. Created a missing local player-save directory. No texture regeneration was required for the tested setup.
5. First loading attempt became unresponsive (ping alive, SSH handshake timed out); 512 MiB LZ4 ZRAM, stopped EmulationStation, and systemd cgroup memory protection allowed subsequent tests to reach gameplay. The Wayland compositor remained active.
6. Replaced SDL only in the direct-rendering test with Debian SDL2 2.32.4 plus libsamplerate. Hidden Vulkan window creation succeeded; the game then rejected Vulkan 1.0.
7. Mesa 26.3.3 plus libdisplay-info.so.3 were extracted privately. Vulkan instance/device probe reported Mali-G31 MC1, Vulkan 1.3.363 (not conformant, experimental warning). Direct presentation reached gameplay. Its exclusive fullscreen mode exposed only 640×480, clipping menus.
8. Fake WSI at 16:9 preserved menu geometry. Lower resolutions traded sharpness for potential speed. 512×288 was the best compromise in the final comparisons; 480×270 reduced text readability and produced worse later samples.
9. Final device configuration: a single visible launcher, automatic ZRAM, no 180-second timer, private final runtime, preserved existing game data and art, memory cap and emergency guard. **The final configuration was subsequently tested on the physical RG35XX Pro:** apply succeeded, Hades ran, Select + Start exited, purge succeeded, and only `Hades.sh` remained. Long-session stability was not validated.

## Measured samples

Last 11 reported presented-frame samples (FPS) in the final Mesa 26.3.3 tests. Game scene, timing, thermals and controller input were not controlled, so these are descriptive samples, not a reproducible performance benchmark or 1% lows. The 30 FPS cap applied to menus and gameplay.

| Mode / dimensions | Last 11 samples | Mean | Range |
|---|---|---:|---|
| Direct, 640×480 | 12.8,17.4,16.9,16.4,10.9,10.7,11.0,13.5,13.2,12.6,11.7 | 13.4 | 10.7–17.4 |
| Fake, 640×360 | 14.4,15.6,15.1,14.5,14.1,15.2,13.2,14.3,16.5,16.5,16.4 | 15.1 | 13.2–16.5 |
| Fake, 512×288 | 12.8,18.7,17.4,17.6,18.4,17.7,17.2,14.8,14.8,18.6,18.0 | 16.9 | 12.8–18.7 |
| Fake, 480×270 | 16.1,15.5,20.2,22.6,12.8,14.8,15.1,16.7,12.4,12.6,13.1 | 15.6 | 12.4–22.6 |

Older Mesa 26.1.6 at 640×480 fake WSI reached later gameplay near 10–16 FPS; 640×360 fake WSI later samples were 13.9, 14.1, 14.2, 15.7, 15.9. Different runs/scene loads are not directly comparable. Early 30 FPS menu samples are not evidence of 30 FPS gameplay.

512×288 renders 64% as many pixels as 640×360; its measured improvement was much smaller than the ideal pixel-proportional uplift. This implies additional bottlenecks, but no controlled CPU/GPU profiling was done. Direct 16:9 presentation was not solved; the source used SDL fullscreen and selected the closest physical mode, and only 640×480@60 was exposed. The loader's scale setting was UI scale, not a proven camera zoom setting.

## Known limitations and stopping point

- Goal of a stable 20 FPS minimum was **not met**; 30 FPS is not claimed.
- Camera/character visibility not fixed. Menu clipping at 4:3 and poor legibility at 480×270 are why final 16:9 is retained.
- Experimental, non-conformant PanVK driver; possible driver hangs, OOM exits or other errors remain. ZRAM and cgroup protections reduce risk but are not guarantees. Do not hard-power-off unless necessary.
- Normal-length sessions are enabled, so the old 180-second test cap is removed; prolonged stability was not verified.
- No fresh installation, other SoCs, other firmware versions, game completion, or all combat rooms were tested.
- No engine reimplementation, game asset reproduction, DRM bypass, game distribution or official PortMaster submission is part of this work.

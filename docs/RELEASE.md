# Suggested GitHub release

Repository: `hades-h700-port`

Description: Experimental Hades compatibility integration for the Anbernic RG35XX Pro (H700) on ROCKNIX, with a guided installer, private PanVK runtime, memory safeguards and reproducible test notes.

Topics: `hades`, `rocknix`, `anbernic`, `rg35xx-pro`, `allwinner-h700`, `arm64`, `panfrost`, `panvk`, `vulkan`, `linux-gaming`, `retro-handheld`, `game-compatibility`

Tag: `v0.1.1-experimental`

Title: Hades H700 v0.1.1 — Experimental compatibility integration

Mark as a pre-release. Attach the source-only release ZIP. Do not upload installed game folders, commercial art, game binaries, APKs, third-party loader code, or runtime binaries.

Release notes:
- Selected configuration and consolidated launcher verified on an RG35XX Pro running ROCKNIX 20261201.
- Adds specific upstream attribution to R36S Port Hub and precise loader requirements.
- Hardens the setup transaction: binary/APK header checks, path checks, exclusive lock, atomic journal, interrupted-rollback recovery and safer temporary setup files.
- Includes a Windows guided installation menu and a CLI installer for a compatible local loader/game installation.
- Uses checksum-pinned private Mesa PanVK runtime, the selected 512×288 16:9 fake-WSI profile, ZRAM and memory safeguards.
- Local art reuse, EmulationStation metadata, rollback and cleanup.
- 23 automated tests passed. The new installer is not yet physically verified; the Windows wrapper has not been executed on a Windows host.
- Observed final gameplay sample mean 16.9 FPS; stable 20 FPS, camera adjustment and prolonged stability remain unresolved.
- No commercial content or upstream binaries included.

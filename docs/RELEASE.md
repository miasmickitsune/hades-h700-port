# Suggested GitHub release

Repository: `hades-h700-port`

Description: Experimental Hades compatibility integration for the Anbernic RG35XX Pro (H700) on ROCKNIX, with a guided installer, private PanVK runtime, memory safeguards and reproducible test notes.

Topics: `hades`, `rocknix`, `anbernic`, `rg35xx-pro`, `allwinner-h700`, `arm64`, `panfrost`, `panvk`, `vulkan`, `linux-gaming`, `retro-handheld`, `game-compatibility`

Tag: `v0.2-experimental`

Title: Hades H700 v0.2 — Experimental compatibility integration

Mark as a pre-release. Attach the source-only release ZIP. Do not upload installed game folders, commercial art, game binaries, APKs, third-party loader code, or runtime binaries.

Release notes:
- Original migration verified on an RG35XX Pro running ROCKNIX 20261201.
- Adds a Windows guided installation menu and a CLI installer for a compatible local loader/game installation.
- Uses checksum-pinned private Mesa PanVK runtime, the selected 512×288 16:9 fake-WSI profile, ZRAM and memory safeguards.
- Local art reuse, EmulationStation metadata, rollback and cleanup.
- Eleven automated mock tests passed. The new installer is not yet physically verified; the Windows wrapper has not been executed on a Windows host.
- Observed final gameplay sample mean 16.9 FPS; stable 20 FPS, camera adjustment and prolonged stability remain unresolved.
- No commercial content or upstream binaries included.

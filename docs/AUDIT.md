# Final release audit — v0.1.1

## Checked and corrected

- Source-only package: no game binaries, APKs, textures, copied commercial artwork, runtime binaries, credentials, or installed game directories.
- Upstream source explicitly identified: R36S Port Hub / Lag do Lira is the discovery source for the tested community port; no assumption of loader authorship or distribution rights.
- Exact local prerequisites, directory layout, known config keys, and the limitation on Windows game files documented.
- Device and tool preflight, local AArch64 ELF header and APK ZIP readability checks, minimum free space and internal-storage filesystem guard.
- Path containment and symlink guards, no concurrent installer operations, atomic transaction journal, write-intent logging, retry-safe rollback, refusal of unexpected manifest paths, and retention of changed game-list XML on rollback.
- Runtime downloads restricted to the documented five checksum-pinned Debian packages. Extraction is allowlisted; Vulkan probe and dependency checks gate installation.
- Per-run Windows helper directory, constrained remote path, correct exit status propagation, and no password storage. Existing SSH security behavior retained.
- No changes to the 512×288, 30 FPS cap, half-texture and memory-safeguard profile; all four performance means and observed ranges recalculated from the logged samples.
- 23 automated tests pass, including simulated installation orchestration and rollback after interruption. CI also checks the PowerShell wrapper syntax when run on GitHub.

## Release boundaries

The original H700 device configuration and consolidated launcher reached gameplay and exited successfully on the physical RG35XX Pro. The audited installer has not been installed on that physical device. The tests use synthetic local files and mocked runtime checks, do not render the game, and cannot establish performance, driver stability or universal compatibility. PowerShell is not installed in the audit environment; the Windows wrapper was source-reviewed, not executed. Current availability of the pinned packages was not retested; the checksum-verified offline path remains available if the exact packages can be obtained. A separately authorized upstream loader-only release was not verified.

No stable 20 FPS claim is made. The public repository is a standalone compatibility patch, not a complete game distribution.

# Runtime provenance

All files below came from official Debian package metadata and were extracted locally, not installed into the ROCKNIX system image. The repo intentionally ships no binary libraries. Package versions and locations may change; pinned checksums apply to these exact files. Original license notices are carried by their upstream packages; refer to the corresponding Debian copyright files before redistributing any of them.

Base mirror: https://deb.debian.org/debian/

Final graphics runtime:

| Package path | SHA-256 | File(s) used |
|---|---|---|
| pool/main/m/mesa/mesa-vulkan-drivers_26.3.3-1_arm64.deb | 5324b672e27e8abfb31986f0c7f9cfa9b30b63a28b62ca79d45bea6d910b6c67 | libvulkan_panfrost.so, panfrost_icd.json |
| pool/main/libd/libdisplay-info/libdisplay-info3_0.3.0-1+b1_arm64.deb | 96ada7f7f0cd50abd3bc506d8626b8ac421efa3d53413eaba1837807fcfafa42 | libdisplay-info.so.0.3.0 (as libdisplay-info.so.3) |
| pool/main/v/vulkan-loader/libvulkan1_1.4.309.0-1_arm64.deb | f5f576d8b9e5703702a9f3254c8c5d130bef17da9db4aecd46ba86cec7a08930 | libvulkan.so.1.4.309 (as libvulkan.so.1) |
| pool/main/libb/libbsd/libbsd0_0.12.2-2_arm64.deb | 6827c1b3ad8dcbf3478803f9150359433e3376a3bde01c4503888a22eb3924e3 | libbsd.so.0 |
| pool/main/libm/libmd/libmd0_1.1.0-2+b1_arm64.deb | 772e86842fd3fa1816a0cfee4833a73996aaa550461491543b886b9c8f999052 | libmd.so.0 |

Retired test packages (not required for final fake WSI):

- Mesa 26.1.6-1~bpo13+1, ARM64: SHA-256 84716b35d0511884a83eaeb7e6521ec9ec7c3719c0192196b5d6200d2a6f414d.
- libdisplay-info2 0.2.0-2, ARM64: 9719d01a5eaef520f41ee576af111c8f4c59246a8861178504d066b86d2ba7c9.
- libsdl2-2.0-0 2.32.4+dfsg-1, ARM64: 6312ccbc29645ac5cc9dde9f9ed8bd5c85a0233690c270c83c963b49f8cd49d5.
- libsamplerate0 0.2.2-4+b2, ARM64: 5d9fad694b249d48d8457e1242ab60e04db6a30d7d56f80c6ae463ff122147ec.

The final private runtime rewrites the ICD JSON library path to `/storage/roms/ports/hades/runtime-h700/libvulkan_panfrost.so`. Launcher uses private LD_LIBRARY_PATH, VK_DRIVER_FILES and VK_ICD_FILENAMES, and PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1 (required by experimental PanVK for this GPU). Existing ROCKNIX SDL and the remaining system libraries are used. The legacy finalizer transforms the existing experimental launcher and does not download anything. The v0.2 public installer downloads these five packages, verifies their SHA-256 digests, extracts only allowlisted files, and checks the GPU before activating the runtime.

Reproducibility note: v0.2 automates private runtime preparation for a compatible local loader and game installation. The new installer has passed mock tests but has not been physically verified on a fresh device. It does not supply upstream game files, textures, or loader binaries.

Sources: [Mesa 26.3.0 release notes](https://docs.mesa3d.org/relnotes/26.3.0.html), [PanVK architecture/support table](https://docs.mesa3d.org/drivers/panfrost.html), [Debian packages](https://packages.debian.org/).

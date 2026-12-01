# Boot a Sotlas kernel with UEFI

From the repository root or an extracted native SDK, use a Sotlas x86-64
compiler with `--link-uefi` support:

```sh
bash scripts/build_uefi.sh ./bin/sotlas-native build/uefi --run
```

Substitute the path to your native compiler. The output directory must be new.
The build creates `build/uefi/esp/EFI/BOOT/BOOTX64.EFI`. Omit `--run` to
build the image without QEMU. The boot test defaults to the 4 MiB OVMF code
and variable-store files under `/usr/share/OVMF`. Set `OVMF_CODE` and
`OVMF_VARS` to use a different matched pair.

The loader and kernel are compiled independently. The image bundles the
kernel, so the EFI System Partition only needs `BOOTX64.EFI` at the
fallback boot path. The [boot contract](../../docs/native_kernel_uefi.md)
covers the object signatures, memory map and handoff.

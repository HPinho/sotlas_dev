# Read files from a VirtIO disk

Run from a native Sotlas SDK with QEMU on Linux x86-64:

```sh
bash scripts/build_fat16.sh ./bin/sotlas-native build/kernel-fat16 --run
```

The script builds the kernel, creates a read-only FAT16 test disk and
boots the kernel over both VirtIO PCI transports. See the
[filesystem contract](../../docs/native_kernel_fat16.md).

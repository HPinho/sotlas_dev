# Read files from a VirtIO disk

Run from a native Sotlas SDK with QEMU on Linux x86-64:

```sh
bash scripts/build_fat16.sh ./bin/sotlas-native build/kernel-fat16 --run
```

The script builds the kernel and a separate Sotlas user program. QEMU
tests read-only FAT16 over both VirtIO PCI transports and runs the user
program selected by `/boot/start.cfg` in ring 3. See the
[filesystem contract](../../docs/native_kernel_fat16.md).

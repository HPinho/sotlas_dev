# Read and write a VirtIO disk from Sotlas

Run the freestanding example with the native SDK on Linux x86-64:

```sh
bash scripts/build_virtio.sh ./bin/sotlas-native build/kernel-virtio --run
```

The script creates its own raw disk image and verifies the bytes written
by the kernel through legacy PCI port I/O and modern PCI MMIO. See the
[driver contract](../../docs/native_kernel_virtio.md)
for the supported device profile and API.

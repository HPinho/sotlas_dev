# Native VirtIO block storage

The freestanding x86-64 kernel can read and write a raw disk through
legacy port I/O or modern VirtIO PCI MMIO on the QEMU PC machine. The driver
is written in Sotlas. The native compiler emits the kernel object and links its
Multiboot image without Python, a C compiler or an external linker.

## Run the example

From an installed Linux x86-64 Sotlas SDK with QEMU on the host:

```sh
bash scripts/build_virtio.sh ./bin/sotlas-native build/kernel-virtio --run
```

The example boots with an absent disk, then with read-only and writable
disks on each transport. The read-only tests verify a successful read and
rejection of a write before DMA submission. The writable tests use a
write-back disk, inject an I/O error into a single sector read and a cache
flush, and mask the device interrupt to exercise the deadline. They verify
that failed reads leave the caller's buffer unchanged, retry the failed
flush, wrap the queue, reset the device and reopen it by its PCI address. The host compares
the written sector with the expected bytes after each transport test.

The example also checks DMA and page-table reclamation and verifies that
a failed modern open preserves existing MMIO window mappings. See the
[QEMU blkdebug documentation](https://www.qemu.org/docs/master/devel/testing/blkdebug.html).

## Driver contract

- Call `native_virtio_block_open` after installing the kernel IDT and PIC,
  starting the PIT and initializing the physical page allocator. To also
  discover modern devices, initialize the kernel VM and use
  `native_virtio_block_open_at` with a reserved span of four consecutive
  virtual pages. To select a specific bus-zero function, call
  `native_virtio_block_open_pci` with the window and the PCI configuration
  address `0x80000000 | (slot << 11) | (function << 8)`. A returned handle
  with `pci == 0` indicates failure. Keep one live handle on the boot
  processor and pass it by mutable reference to sector operations and close.
- Each request transfers one 512-byte sector. The caller supplies valid,
  accessible memory for the entire transfer. The `_read_status` and
  `_write_status` functions distinguish invalid arguments, write protection,
  device I/O errors, unsupported requests, timeouts and queue failures.
  The boolean wrappers report success only. A failed read leaves the
  destination untouched. A completed device I/O error allows the queue
  to continue, while a timeout or invalid completion requires close and
  reopen. A timed-out write may already have reached the device.
- A successful write reports request completion. Call
  `native_virtio_block_flush` to flush the device cache. Use `can_flush`
  to inspect negotiation of this feature. Flush returns
  `NATIVE_BLOCK_UNSUPPORTED` when the device does not offer it.
- The interrupt handler acknowledges the device and the PIC. The driver
  accepts one outstanding request and verifies its completion descriptor
  and status. The modern transport also verifies the used byte count.
  Close resets the device before releasing DMA pages. If reset fails,
  those pages remain reserved.

Both transports use identity-mapped DMA memory, a split queue of 4 to 256
entries and an INTx line routed through the PIC on PCI bus zero.
The legacy driver uses the I/O BAR. The modern driver checks PCI capability
chains and BAR bounds, maps the required registers as uncached MMIO and
negotiates `VIRTIO_F_VERSION_1`. It uses 32-bit or 64-bit memory BARs
assigned below 4 GiB and supports the modern-only PCI block device ID.
The configuration and status registers follow the
[VirtIO 1.2 specification](https://docs.oasis-open.org/virtio/virtio/v1.2/virtio-v1.2.html).

The supported kernel storage profile covers discovery, read-only and
writable media, cache flush, error reporting, timeout recovery and resource
reclamation on both transports. MSI-X, IOMMU, concurrent requests, hotplug,
network devices and physical hardware remain outside this profile.

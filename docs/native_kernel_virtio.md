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

The example boots with an absent disk, then with read-only and writable disks
on each transport. It checks that rejected devices leave the page allocator
unchanged, then verifies invalid request arguments, DMA reads, writes and INTx completion.
It submits enough requests to wrap the ring, closes the driver and checks
that the DMA pages and any MMIO page-table allocation are reclaimed. On
the modern transport it also verifies rollback when an MMIO page is
occupied, then reopens the device and reads the written sector. The host
compares the written sector with the expected bytes after each transport test.

## Driver contract

- Call `native_virtio_block_open` after installing the kernel IDT and PIC,
  starting the PIT and initializing the physical page allocator. To also
  discover modern devices, initialize the kernel VM and use
  `native_virtio_block_open_at` with a reserved span of four consecutive
  virtual pages. A returned handle with `pci == 0` indicates failure. Open
  and use the device on the boot processor. Keep one live handle and pass
  it by mutable reference to sector operations and close.
- Each request transfers one 512-byte sector. The caller supplies valid,
  accessible memory for the entire transfer. Reads only copy results from
  the DMA buffer after successful completion. A timeout disables requests
  until the driver is closed.
- The interrupt handler acknowledges the device and the PIC. The driver
  accepts one outstanding request and verifies its completion descriptor,
  byte count and status. Close resets the device before releasing DMA pages.
  If reset fails, those pages remain reserved.

Both transports use identity-mapped DMA memory, a split queue of 4 to 256
entries and an INTx line routed through the PIC on PCI bus zero.
The legacy driver uses the I/O BAR. The modern driver checks PCI capability
chains and BAR bounds, maps the required registers as uncached MMIO and
negotiates `VIRTIO_F_VERSION_1`. It uses 32-bit or 64-bit memory BARs
assigned below 4 GiB and supports the modern-only PCI block device ID.
The configuration and status registers follow the
[VirtIO 1.2 specification](https://docs.oasis-open.org/virtio/virtio/v1.2/virtio-v1.2.html).

The write-through QEMU test establishes visibility in the raw disk image
after exit. MSI-X, IOMMU, concurrent requests, flush, hotplug and physical
hardware remain outside this profile.

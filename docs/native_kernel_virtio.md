# Native VirtIO block storage

The freestanding x86-64 kernel can read and write a raw disk through the
legacy VirtIO PCI transport on the QEMU PC machine. The driver is written
in Sotlas. The native compiler emits the kernel object and links its
Multiboot image without Python, a C compiler or an external linker.

## Run the example

From an installed Linux x86-64 Sotlas SDK with QEMU on the host:

```sh
bash scripts/build_virtio.sh ./bin/sotlas-native build/kernel-virtio --run
```

The example boots with an absent disk, a read-only disk and a writable disk.
It checks that rejected devices leave the page allocator unchanged, then
verifies invalid request arguments, DMA reads, writes and INTx completion.
It submits enough requests to wrap the ring, closes the driver and checks
that all four DMA pages are reclaimed. The host compares the written disk
sector with the expected bytes after QEMU exits.

## Driver contract

- Call `native_virtio_block_open` after installing the kernel IDT and PIC,
  starting the PIT and initializing the physical page allocator. Open and
  use the device on the boot processor. Keep one live handle and pass it
  by mutable reference to sector operations and close.
- Each request transfers one 512-byte sector. The caller supplies valid,
  accessible memory for the entire transfer. Reads only copy results from
  the DMA buffer after successful completion. A timeout disables requests
  until the driver is closed.
- The interrupt handler acknowledges the device and the PIC. The driver
  accepts one outstanding request and verifies its completion descriptor,
  byte count and status. Close resets the device before releasing DMA pages.
  If reset fails, those pages remain reserved.

The supported profile is a writable legacy VirtIO block device on PCI bus
zero, using the I/O BAR and an INTx line routed through the PIC. The driver
uses identity-mapped DMA memory and accepts split queue sizes from 4 to
256. Modern VirtIO PCI, MSI-X, concurrent submission, flush and physical
hardware are outside the tested profile. The write-through QEMU test
establishes visibility in the raw disk image after exit.

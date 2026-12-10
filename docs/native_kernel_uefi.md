# Native x86-64 UEFI boot

`sotlas-native --link-uefi LOADER.o KERNEL.o BOOTX64.EFI` links two native
ELF64 objects into a relocatable PE32+ EFI application. The startup bridge
accepts the firmware's x64 calling convention and the EFI loader uses the
existing native Win64 scalar bridge to call firmware. The PE has no OS
imports. The linked ELF kernel is stored in a read-only section and the
firmware loader may relocate the surrounding PE.

The source entry points are the example loader's
`uefi_main(handle:u64, system_table:u64, image:u64, size:u64, thunk:u64)->u64`
and the bare kernel's `kernel_main(low:u32, high:u32)->u32`. The linker checks
the entry ABIs and rejects absolute ELF relocations in the loader, extra
firmware-loader imports, hosted kernel objects and the
Multiboot-specific interrupt dispatcher. An invalid input is rejected
before the output is opened. The [example](../examples/native_uefi_boot/README.md)
builds both original Sotlas sources with host build tools absent from PATH.

## Firmware handoff

The loader validates the firmware table signatures and the embedded ELF
segment. It reserves the kernel's linked physical address at 4 MiB and a
separate 64 KiB stack, copies the load segment and clears BSS and page
padding. The loader obtains the final memory map after those allocations
and passes its current key to `ExitBootServices`. A stale key triggers a
fresh map and retry, up to four calls. The map buffer holds 128 KiB. An
oversized map before exit is reported to firmware. After a failed exit
attempt, the loader stays within the memory-map/exit path and halts if it
cannot complete the transition.

The kernel starts at ring 0 with maskable interrupts disabled, a clear
direction flag and a 16-byte-aligned stack before the call. Recombine
`low` and `high` to obtain the address of eight consecutive little-endian
`u64` words:

| Word | Meaning |
| --- | --- |
| 0 | Handoff identifier `0x314946454c544f53` |
| 1 | Memory map address |
| 2 | Memory map byte length |
| 3 | Firmware descriptor stride in bytes |
| 4 | Descriptor version, currently 1 |
| 5 | Physical start of the copied kernel |
| 6 | Reserved kernel extent, including BSS and page padding |
| 7 | Base of the 64 KiB kernel stack |

The handoff and map remain in the loader image. `native_kernel_pages_init_uefi`
validates the handoff and walks the [firmware memory descriptors](https://uefi.org/specs/UEFI/2.10/07_Services_Boot_Services.html#efi-boot-services-getmemorymap)
using the supplied stride. It registers non-runtime conventional pages
within the first GiB with the native physical allocator. It reserves low
memory, the kernel image and BSS, the stack, the handoff, and the map.
Firmware allocations remain reserved. Returning from the kernel halts
the processor.

## Verification profile

The Linux SDK CI boots the removable-media image under x86-64 QEMU with
OVMF. The guest checks the map, private stack, BSS and initialized data.
It allocates two aligned pages, verifies their initial contents, writes to
both, and releases them. It checks that a released handle cannot be used or
released again. A synthetic map exercises descriptor stride, overflow
rejection and reservation precedence. The build also checks deterministic
linking and rejection of invalid loader and kernel objects.

The supported profile uses unsigned x86-64 UEFI, a bundled single-segment
ELF kernel at a fixed address and firmware-provided identity mappings.
Secure Boot signing, loading a separate kernel file at boot, physical
hardware certification, kernel-owned page tables and interrupt setup are
separate capabilities.

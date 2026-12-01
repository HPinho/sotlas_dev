# Native x86-64 user-process foundation

The Multiboot profile boots two ring-3 tasks. A PIT interrupt switches
between them. Each task uses its own CR3 root, read-only executable code,
writable NX data and stack pages, and an unmapped stack guard. The
low identity map, interrupt table and TSS stack stay supervisor-only.

The Sotlas runtime installs flat ring-3 segments and a 64-bit TSS
with a dedicated privilege-transition stack. Its I/O-map offset
denies user port I/O. The native `sotlas_x86_user_tables` intrinsic
emits `LGDT` and `LTR`. As with the other bare-metal operations,
the compiler checks its machine signature and requires `unsafe`.
Hosted linkers reject the resulting privileged object.

## Boot and verify

```sh
bash scripts/build_kernel.sh ./bin/sotlas-native build/kernel-processes --processes --run
```

Use the path to a current native compiler. The SDK includes the original
sources and this build script. The build emits `kernel.elf` using the
native linker. Omit `--run` to produce the image without an emulator.

The boot gate checks that both tasks enter ring 3 and invoke
`INT 0x80`. The example uses RAX for a call number, RDI for an
argument and RAX for the return value. It implements a mailbox report
and task exit. The timer must preempt both tasks before a test workload
attempts a supervisor-page read. The kernel observes the user-mode
page fault, stops scheduling that task and resumes the other. Distinct
mailbox data at the same virtual address and preserved stack, GPR and
XMM values are checked in the guest. The kernel switches back to its
original root before returning both task allocations to the page pool.

## Runtime contract

`native_user_install` requires the native Multiboot interrupt profile,
an initialized physical page allocator and interrupts disabled. It
installs the TSS once and reserves its eight-page stack until shutdown.
`native_user_create` copies at most one page of caller-supplied
position-independent machine code. The process spans seven contiguous
physical pages, including page tables. Treat the descriptor as a unique
allocator claim. Switching requires a live descriptor with interrupts
disabled on the supervisor stack. Release requires a different active root.

The native interrupt bridge saves 15 general registers, the five IRETQ
words and a 512-byte FXSAVE image. The context helpers copy these
between the current interrupt stack and 84 words of kernel-owned
storage. The vector and error code remain on the current interrupt
stack. The example owns the scheduling policy and the trap dispatch.

This is a single-CPU profile with two embedded machine-code workloads.
The example expresses those workloads as byte sequences in Sotlas.
Independent Sotlas userspace executables, a general syscall ABI,
a process loader, SMP, and integration with the UEFI kernel entry
remain separate milestones.

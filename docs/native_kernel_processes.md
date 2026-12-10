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

The boot gate runs twice, first with instruction probes and then with two
independently compiled and linked Sotlas programs delivered as Multiboot
modules. In both runs, tasks enter ring 3 and invoke
`INT 0x80`. The example uses RAX for a call number, RDI for an
argument and RAX for the return value. It implements a mailbox report
and task exit. Call 4 with argument zero yields to the other runnable
task and returns zero when execution resumes. It returns immediately when
only one task remains. Call 5 with argument zero returns the monotonic PIT
tick count since timer start. The two independently linked programs check
that they can yield and that the clock advances.
Call 6 puts the caller to sleep for 1 to 10,000 PIT ticks. It returns
zero when the task resumes or `-1` for a duration outside that range.
The scheduler skips sleeping tasks. If every remaining task is asleep,
the kernel waits for PIT interrupts until a deadline expires. The boot
test checks overlapping sleeps, idle wakeup with a single remaining task
and elapsed ticks after each call.

Call 7 sends an unsigned 32-bit word to the peer. It returns zero after
enqueueing or `-1` if the peer has exited or its queue is full. Call 8
with argument zero receives the oldest word from the caller's own queue,
or returns `-1` when the queue is empty. Each receive queue holds four
words. Calls are nonblocking and pass words through kernel-owned storage.
The boot gate checks bidirectional delivery, FIFO order and wraparound,
queue isolation, backpressure and rejection of sends to a faulted task.

Call 9 receives with a deadline of 1 to 10,000 ticks. A queued word is
returned immediately. With an empty queue and a live peer, the task waits
until delivery or its deadline. The return values are the received word,
`-1` for timeout, `-2` for a terminated peer and `-3` for an invalid
duration. Send completes a pending receive directly when the deadline
has yet to expire. The kernel can idle while both tasks wait.

The timer must preempt both tasks before a test workload attempts a
supervisor-page read. On the resulting user-mode page fault, the kernel
switches to the survivor's address space, reclaims the failed task's
pages and then resumes the survivor. The final exit switches back to the
original kernel root before returning the remaining process allocation.
Distinct mailbox data at the same virtual address and preserved stack,
GPR and XMM values are checked in the guest.

## Build an independent user program

Compile an object with a `pub fn user_main()->u32` entry, then link it:

```sh
sotlas-native --build-obj program.o source-root source-root/program.sotlas
sotlas-native --link-user program.o program.elf
```

The linker emits an ELF64 read/execute segment at virtual address
`0x40000000`. It reserves the last 16 bytes of that page for the exit
trampoline. Programs with writable statics get a second segment at
`0x40001000`, with at most 4 KiB of initialized data and zero-filled
storage combined. The data page is writable and non-executable. Program
images with both segments are at most 8 KiB on disk.

The linker checks the entry signature and rejects hosted syscalls and
writable executable sections. The loader accepts both the original
single-segment profile and the new two-segment profile. It validates the
incoming header, permissions, offsets, file and memory sizes, and entry
bounds before allocating. Boot tests reject truncated images, executable
data segments, oversized data and entry points in data without consuming
process pages.

Native applications can declare the typed `sotlas_x86_user_call(u32,u32)->i64`
intrinsic and invoke it inside `unsafe`. The object carries the bare-object
flag and hosted linkers reject it. The kernel provides an RX exit
trampoline and a SysV-aligned initial stack. Returning a value from
`user_main` invokes the example's exit service with that value.

## Runtime contract

`native_user_install` requires the native Multiboot interrupt profile,
an initialized physical page allocator and interrupts disabled. It
installs the TSS once and reserves its eight-page stack until shutdown.
`native_user_create` copies at most one page of caller-supplied
position-independent machine code. The process spans seven contiguous
physical pages, including page tables. `native_user_load_image` uses the
same allocation path and sets the initial entry from the validated ELF.
Treat the descriptor as a unique
allocator claim. Switching requires a live descriptor with interrupts
disabled on the supervisor stack. Release requires a different active root.
`native_user_copy_from` and `native_user_copy_to` transfer bytes between a
kernel-owned buffer and one mapped user page. Both check the process claim
and page bounds. The latter accepts only writable data and stack pages.
The caller holds the process live and supplies enough kernel buffer space.
The FAT16 boot example uses these primitives for bidirectional serial I/O.

The native interrupt bridge saves 15 general registers, the five IRETQ
words and a 512-byte FXSAVE image. The context helpers copy these
between the current interrupt stack and 84 words of kernel-owned
storage. The vector and error code remain on the current interrupt
stack. The example owns the scheduling policy and the trap dispatch.

This single-CPU profile uses two fixed scheduling slots and a bounded ELF
loader. A general syscall ABI, additional ELF pages, SMP and integration with the UEFI
kernel entry remain separate milestones.

# Two isolated x86-64 user tasks

Run the native kernel process profile on Linux with QEMU:

```sh
bash scripts/build_kernel.sh ./bin/sotlas-native build/kernel-processes --processes --run
```

The build produces the kernel and separate `faulting.elf` and
`survivor.elf` user images. QEMU first runs the register-preservation
probes, then boots again with both ELF programs as Multiboot modules.
Both boots must report timer switching and isolation of the deliberate
user-mode page fault. See the [process contract](../../docs/native_kernel_processes.md).

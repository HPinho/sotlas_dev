# Two isolated x86-64 user tasks

Run the native kernel process profile on Linux with QEMU:

```sh
bash scripts/build_kernel.sh ./bin/sotlas-native build/kernel-processes --processes --run
```

The guest must report both successful timer switching and isolation of
the deliberate user-mode page fault. It then exits through QEMU's
test device. See the [process contract](../../docs/native_kernel_processes.md).

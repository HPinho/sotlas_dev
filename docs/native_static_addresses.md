# Native static scalar addresses

A typed scalar `static` has a stable address in the native executable.
Use `unsafe { (&reading) as *const u32 }` for a read-only address of a
`u32` static. To obtain a writable address, declare `static mut` and use
`unsafe { (&mut counter) as *mut u64 }` for a `u64` static.

The pointee type must match the declared type. Constant scalar
declarations fold to values, so taking their address is rejected.
Local bindings still shadow static declarations with the same name.

The address refers to the same storage used by direct reads and
writes, including zero-initialized and nonzero-initialized statics.
It can be passed to functions or used with [`pivot`](native_pivot.md).

The [native contracts](../tests/native/contracts/manifest.txt) exercise
address identity, reads, writes, local shadowing and rejected casts.

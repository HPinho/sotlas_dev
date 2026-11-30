# Native pivot compare-and-swap

Inside `unsafe`, `pivot(address, expected, desired)` atomically reads
the value at a mutable 32-bit or 64-bit unsigned integer pointer. When
the value equals `expected`, `pivot` replaces it with `desired`. It
returns the old value on both paths, so a result equal to `expected`
indicates success.

For example, `let observed: u32 = unsafe { pivot(address, 7, 42) };`
uses an address of type `*mut u32`. The expected and desired operands
must have the pointee type.

The address can come from [a named mutable scalar static](native_static_addresses.md).

The native x86-64 backend emits `LOCK CMPXCHG`. An unaligned address
traps before the memory operation. The caller supplies live, writable
storage and coordinates access to shared memory.
The same storage can be accessed with [native atomic loads and stores](native_atomic_access.md).

The [native contracts](../tests/native/contracts/manifest.txt) check
success, failure and rejected uses. The
[machine-code regression test](../tests/test_sotlas_native_migration_sv851.py)
checks the lock prefix for both operand widths.

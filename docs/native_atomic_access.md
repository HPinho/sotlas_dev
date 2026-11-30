# Native atomic operations

The x86-64 backend implements the operations already named by the
standard-library atomic wrappers.

| Operation | Pointer | Result |
|---|---|---|
| `__atomic_load_u32(address)` | `*const u32` or `*mut u32` | `u32` |
| `__atomic_load_u64(address)` | `*const u64` or `*mut u64` | `u64` |
| `__atomic_store_u32(address, value)` | `*mut u32` | Statement |
| `__atomic_store_u64(address, value)` | `*mut u64` | Statement |
| `__atomic_exchange_u32(address, value)` / `__atomic_exchange_u64(address, value)` | Mutable pointer of matching width | Previous word |
| `__atomic_add_u32(address, value)` / `__atomic_add_u64(address, value)` | Mutable pointer of matching width | Previous word |
| `__atomic_sub_u32(address, value)` / `__atomic_sub_u64(address, value)` | Mutable pointer of matching width | Previous word |
| `__atomic_cmpxchg_u32(address, expected, desired)` / `__atomic_cmpxchg_u64(address, expected, desired)` | Mutable pointer of matching width | Observed word |

Call the primitives inside `unsafe`. Each supplied value must match the
pointee type. Every operation checks natural alignment before accessing
its target address, and a misaligned pointer traps.

The backend keeps atomic accesses in source order and emits a naturally
aligned `MOV` for loads and an implicitly locked memory `XCHG` for
stores and exchanges. Arithmetic uses `LOCK XADD` and wraps at the word
width. Subtraction adds the negated operand at that width. Compare-and-swap
uses the same `LOCK CMPXCHG` path as [`pivot`](native_pivot.md), with the
width fixed by the intrinsic name.

The caller supplies live storage and uses these operations consistently
for concurrent access. These primitives use fixed x86-64 ordering.

The [native contracts](../tests/native/contracts/manifest.txt) cover
execution, misuse and traps. The
[machine-code regression test](../tests/test_sotlas_native_migration_sv851.py)
checks the load, store and update encodings at both widths.

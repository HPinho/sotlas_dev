# Native atomic loads and stores

The x86-64 backend implements the operations already named by the
standard-library atomic wrappers.

| Operation | Pointer | Result |
|---|---|---|
| `__atomic_load_u32(address)` | `*const u32` or `*mut u32` | `u32` |
| `__atomic_load_u64(address)` | `*const u64` or `*mut u64` | `u64` |
| `__atomic_store_u32(address, value)` | `*mut u32` | Statement |
| `__atomic_store_u64(address, value)` | `*mut u64` | Statement |

Call the primitives inside `unsafe`. The store value must match the
pointee type. Every operation checks natural alignment before accessing
its target address, and a misaligned pointer traps.

The backend keeps atomic accesses in source order and emits a naturally
aligned `MOV` for loads and an implicitly locked memory `XCHG` for
stores. The caller supplies live storage and uses these operations and
[`pivot`](native_pivot.md) consistently for concurrent access.

The [native contracts](../tests/native/contracts/manifest.txt) cover
execution, misuse and traps. The
[machine-code regression test](../tests/test_sotlas_native_migration_sv851.py)
checks the load and store encodings at both widths.

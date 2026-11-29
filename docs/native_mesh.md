# Native mesh records

A `mesh` declares a record whose fields can request alignment. Write
`value: u16 align(8);` to place a two-byte value at an eight-byte
boundary. The compiler preserves declaration order and pads each field
to the greater of its natural and requested alignment. The record size
includes trailing padding so arrays of the record keep field alignment.

The native x86-64 profile accepts requested alignments of 1, 2, 4 and 8
bytes. The request can use an integer literal or a supported integer
constant expression. Requests outside these bounds and duplicate fields
are compilation errors.

Use `align_of::<T>()`, `span_of::<T>()`, `stride_of::<T>()` and
`field_offset!(T, field)` to inspect and assert the layout. These queries
use the same field offsets as constructors and field access at runtime.

The [native contracts](../tests/native/contracts/manifest.txt) check
local and static storage, nested arrays, field addresses and rejection
of invalid layouts.

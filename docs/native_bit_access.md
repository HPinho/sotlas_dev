# Native bit access

Use `.slit[lo..hi]` to extract an inclusive bit range and `.notch[n]` to
read a single bit. Bit zero is the least significant bit.
Use `.strand` to reverse the order of the eight bytes in a `u64` word.

```sotlas
const TYPE_BIT: usize = 4;

fn header_type(header: u16) -> u8 {
    return header.slit[TYPE_BIT..TYPE_BIT + 3] as u8;
}

fn has_payload(header: u16) -> bool {
    return header.notch[15] == 1;
}

fn swap_packet_word(word: u64) -> u64 {
    return word.strand;
}
```

The native x86-64 compiler accepts unsigned `u8`, `u16`, `u32`, `u64` and
`usize` operands. An untyped integer literal uses `u64`. All three accessors
return `u64`; use an explicit cast if the destination has a narrower type.
`.notch` returns zero or one. `.slit[0..63]` on a `u64` returns the full word.
The operand is evaluated once. The compiler lowers the extraction to an
unsigned shift and mask. `.strand` zero-extends narrower unsigned operands to
`u64` first, preserving the reference compiler's eight-byte semantics. For
example, `0x1234` becomes `0x3412000000000000`. The x86-64 backend emits `bswap`
for this operation. A second `.strand` restores the original `u64` value.

Bounds are compile-time unsigned expressions. Integer literals, unsigned
module constants and checked arithmetic follow the
[fixed-array dimension evaluator](native_array_dimensions.md). A bound may
not use a runtime local or parameter. The compiler rejects reversed ranges,
positions outside the operand width and non-unsigned bases. `slit` and `notch`
can still be used as ordinary field names outside the bit-access syntax.

## Fixed-width word operations

The native compiler recognizes these operations with an explicit `::<T>`
suffix. Choose `u8`, `u16`, `u32` or `u64`. Each operand and the result
have type `T`, including counts and rotation distances. Untyped literals
must fit that width. Calls without the suffix use ordinary name resolution.

| Operation | Result |
| --- | --- |
| `count_ones`, `count_zeros` | Number of matching bits over the entire word |
| `leading_ones`, `leading_zeros` | Length of the matching run from the most significant end |
| `trailing_ones`, `trailing_zeros` | Length of the matching run from the least significant end |
| `reverse_bits` | Reverses the order of all bits |
| `swap_bytes` | Reverses byte order within the selected width and preserves bit order within each byte |
| `rotate_left`, `rotate_right` | Rotates the first operand by the second operand modulo the word width |

A run spanning the entire word returns its width. A rotation by zero or a
multiple of the width preserves the input. Swapping bytes in a single byte
also preserves the input.

Operands execute once in source order. If the first operand propagates an
error, the rotation distance is never evaluated. The compiler lowers the
operations to unsigned shifts, masks and arithmetic in Target IR. Module
constants, static initializers and `comptime` use the same operations within
the constant evaluator's existing 128-instruction limit. No CPU-specific
population count or bit scan extension is required.

## Unsigned arithmetic and overflow

The native compiler accepts the following binary operations with the
same explicit width syntax. Both arguments and the result use the selected
unsigned type. The compiler evaluates the left argument first, then the
right, once each. An error propagated by the left argument skips the right.

| Operation | Result for a word of width W |
| --- | --- |
| `add_carry` | One if the sum exceeds the largest word, otherwise zero |
| `sub_borrow` | One if the first operand is smaller than the second, otherwise zero |
| `mul_high` | Upper W bits of the full 2W-bit product |
| `saturating_add`, `saturating_mul` | Exact result capped at the largest word |
| `saturating_sub` | Difference with a lower bound of zero |
| `strict_add`, `strict_sub`, `strict_mul` | Exact result or a failed arithmetic guard |
| `midpoint`, `midpoint_ceil` | Mean rounded down or up, even when the sum exceeds one word |
| `abs_diff` | Unsigned distance between the operands in either order |

An evaluated strict overflow rejects a constant initializer or `comptime`
expression. At runtime the generated guard traps before a wrapped result
can be used. A trap terminates execution and does not run deferred cleanup.
Use saturation for a bounded result or inspect the carry, borrow or high
word when the caller needs to recover.

For a 64-bit product the compiler multiplies 32-bit halves and combines the
partial products and carries. This exposes the high half of a 128-bit product
without requiring a 128-bit type. Existing arithmetic operators keep their
usual behavior.

This covers reads of values already available to the program. Assigning to
these accessors, variable bit ranges and use in module constant
initializers are outside the native profile. Pointer dereference and MMIO
keep their own access and safety rules.

The [native contract cases](../tests/native/contracts/README.md) cover every
unsigned width, the full word and its top bit, field reads, one-time operand
evaluation, constant bounds, eight-byte reversal and rejection of invalid requests.

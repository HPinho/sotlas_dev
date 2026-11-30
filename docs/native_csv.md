# Native CSV reading and writing

The native SDK provides allocation-free CSV operations in
`runtime/native/csv.sotlas` and `runtime/native/csv_writer.sotlas`. They use
`NativeByteSlice` from the native text module. The original Sotlas
[inventory example](../examples/native_csv/README.md) validates a header, reads
counts, writes canonical rows and reads its output again.

## Reading

Create a `NativeCsvReader` with `native_csv_open(input)`, then pass its address
to `native_csv_next`. Each successful result contains:

| Field | Meaning |
| --- | --- |
| `status` | 0 for a field, 1 for invalid metadata, 2 for EOF, 3 for malformed CSV |
| `raw` | Borrowed encoded contents, excluding enclosing quotes and separators |
| `length` | Decoded byte count, after collapsing doubled quotes |
| `quoted` | Whether the field used enclosing quotes |
| `row_end` | Last field in the record, including an unterminated final line |
| `row`, `column` | Zero-based record and field indices |
| `offset` | Field start on success, offending byte on syntax error |

Commas delimit fields; LF and CRLF delimit records outside quotes. A bare CR
outside a quoted field is an error. Quoted fields may contain commas, CR/LF
and doubled quotes. After a closing quote, only a separator or EOF is valid.
Quotes inside unquoted fields are errors. Spaces are data and are not trimmed.
The error offset for an unclosed quote is the input length.

An empty input contains zero records. A blank line contains one empty field.
A final comma produces a final empty field; a final line ending does not
produce an extra record. Records may contain different field counts: the
application decides whether that is valid for its schema.

`native_csv_next` advances only after a successful field. EOF and errors leave
the reader unchanged, so repeating a failed call reports the same result.
Earlier successful fields remain consumed when a later field fails. This is a
field iterator over a complete in-memory input, not an incremental file/socket
decoder or a whole-document transaction.

## Decoding fields

`native_csv_decode(field, output, capacity)` copies decoded bytes into separate
caller storage and returns `NativeCsvDecoded { status, length }`. It writes no
NUL terminator. Status 0 means success, 1 invalid metadata, 3 invalid encoded
field contents, 6 insufficient capacity, and 7 overlapping input/output.

The entire field and output range are validated before the first write. A
rejected decode leaves every destination byte unchanged. Empty fields can be
decoded into a null pointer with zero capacity. Output capacity, rather than
only the written prefix, must be disjoint from the raw input field.

The raw slice contains doubled quotes, so use the decoder before interpreting
a quoted field as decoded text. Failed/EOF field
results cannot be decoded. Externally constructed results must have valid raw
syntax and a matching decoded length.

## Reading decimal counts without copying

`native_csv_parse_u64(field)` reads the original field bytes directly and
returns `NativeCsvU64::Ok(value)` or `NativeCsvU64::Err(error)`. It accepts
nonempty ASCII decimal digits, including quoted numbers and leading zeroes.
Signs, spaces, doubled quotes and other nondecimal bytes are rejected. The
error carries the kind, row, column and absolute byte offset. The offset
identifies the first invalid digit or the digit that overflows `u64`.
An empty quoted field reports the byte immediately after the opening quote.
Unusable field metadata produces `InvalidField`. CSV grammar errors are
reported by `native_csv_next` before decimal conversion.

The inventory round-trip example uses this path for counts, including when
it writes the count again. Its original raw-view APIs retain their caller
storage obligations.

## Compiler-checked read-only byte slices

`runtime/native/csv_view.sotlas` provides a native read path taking
`&[u8]` and an active length. An initialized local `[u8; N]` can be passed
to a function taking that slice. The call borrows the array storage and
passes its size at runtime. The callee can read `bytes.length`, index with
a `usize`, or forward the same borrow to another checked slice parameter.
A bounds failure traps before the read. Reads return a byte by value.

This first native slice contract is immutable, byte-oriented and scoped to
calls. The compiler rejects returning, storing or casting the view, taking
the address of an indexed element, mutating the contents through the view,
and declaring a foreign function with the slice ABI. It reserves the
generated slice symbol names so an ordinary raw-pointer declaration cannot
link to the slice calling convention. Slice parameters work with functions
whose definitions are available to the native build. General slice locals,
mutable slices, other element types and borrowed return values are outside
this contract.

`csv_view_next` returns a field, EOF or a typed error. Its cursor and field
contain only byte positions and scalar metadata. Keeping these values does
not extend a borrow. `csv_view_byte` walks decoded bytes without scratch
storage, including doubled quotes, and `csv_view_u64` reports the first
invalid digit or overflow at its source position. Both recheck the field
range against the current slice and active length before indexing.

The [borrowed CSV contract](../tests/native/contracts/cases/csv_borrowed_fields.sotlas)
is a standalone application example with quoted fields, typed syntax errors,
row and column checks, and a numeric total of 42.

## Writing

Create `NativeCsvWriter` with `native_csv_writer_open(data, capacity)`. Append
each field with `native_csv_writer_field(writer, value)` and finish the record
with `native_csv_writer_end_row(writer)`. The writer inserts commas and emits
CRLF record endings. Empty fields are quoted. Fields containing commas,
quotes, CR or LF are quoted, and embedded quotes are doubled. Other fields
are copied unchanged.

| Status | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Invalid writer or source metadata |
| 6 | Insufficient output capacity |
| 7 | Source overlaps writer storage or its control descriptor |
| 8 | Invalid operation state, including ending a row with no fields |

Each field append and each CRLF append is atomic with respect to rejection:
insufficient capacity or invalid metadata leaves bytes and writer state
unchanged. Previously appended fields are retained. This does not make an
entire record or document atomic. `native_csv_writer_view` exposes only output
ending at a complete record boundary; a partially written record returns an
invalid view. The initial zero-record output is valid.

## Storage and format boundaries

Input, output and control descriptors remain caller-owned. Keep all allocations
live, respect their capacities, and provide exclusive access to writable state.
Do not modify input during iteration, forge cursor state or use multiple active
writer copies for the same output. Range/alignment/overlap checks cannot prove
pointer provenance, allocation size, lifetime or concurrent access safety.
The reader rejects overlap between its input and control descriptor; the
writer rejects overlap between output and its descriptor.

Operations preserve bytes, including UTF-8, NUL and non-UTF-8 data. They do not
validate or normalize text encodings, infer column types, trim whitespace,
strip a BOM, choose dialects or open files. Applications can combine them with
the existing Unicode, text, numeric parsing and platform I/O APIs. There is no
hidden allocation, Python parser, C glue, external library or automatic
ownership/lifetime inference in this runtime path.

## Executable gates

Original Sotlas programs cover reader values, syntax/range/metadata
rejections, writer values and rejections, and a writer/reader/decoder round
trip for every byte value. The decimal field contract covers quoted and
unquoted fields, the maximum value, overflow, empty fields, invalid digits
and EOF. Tests include multiline and empty fields, exact
capacity, descriptor aliases, output preservation and a failure after an
already-consumed field. They run through the native contract manifest. The
installed SDK verifier separately compiles and executes the inventory example
with host build tools absent from its native subprocess PATH.

Local fresh-prefix SDK verification passed all 64 contracts and the inventory
example on Windows and Linux/WSL. The installed VSIX also passed its native
project creation, compilation, execution and diagnostic scenario with the new
Windows SDK. The three-host matrix subsequently passed
[CI #1400](https://github.com/HPinho/sotlas_dev/actions/runs/44545711063).

The SDK also includes a [terminal normalizer](../examples/native_csv/README.md#normalize-a-csv-file)
that reads a bounded document from standard input and emits canonical CSV after
the entire input passes validation.

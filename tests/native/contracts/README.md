# Sotlas-native contract tests

Assertions, fixture data, loops and expected values in this suite are checked-in
`.sotlas` programs. They are compiled by the Sotlas-written native compiler and
executed with host tools absent from PATH. No Python test generator, Python
interpreter, C source generation, host compiler or external linker runs in this
test path after a native seed is obtained.

The shell scripts only stage sources, invoke the compiler/programs, compare
process statuses and publish reports. They do not implement JSON parsing,
numeric arithmetic or the assertions under test.

## Run locally

Linux x86-64 or Intel macOS:

```bash
bash scripts/test_native.sh /path/to/sotlas-native build/native-contract-results
```

Windows, with Windows PowerShell or PowerShell 7:

```powershell
./scripts/test_native.ps1 C:/path/to/sotlas-native.exe build/native-contract-results
```

Use a compiler rebuilt with native byte/word division. Output must be a fresh
directory; existing results are preserved. An optional third argument selects
another manifest using the same format. No recursive deletion is performed.

## Test protocol

`manifest.txt` names each case once and explicitly assigns its mode:

| Mode | Required result |
| --- | --- |
| `pass` | Native project check and build succeed; program exits zero |
| `reject` | Check and build return semantic/backend rejection (6 or 7); an existing output remains unchanged |
| `syntax` | Check and build return syntax rejection (5) and preserve an existing output |
| `fault` | Check and build succeed; the child process raises integer divide by zero |
| `trap` | Check and build succeed; the child process traps on an illegal instruction |

Failed positive cases return their nonzero check number. Rejections cannot pass
because of a missing file or arbitrary launcher error. Faults run in child
processes with core dumps/crash dialogs suppressed. A wrong fault/status is a
failure. Empty suites, duplicate names, malformed rows and missing sources fail
the gate rather than silently skipping tests.

The current suite contains 56 cases. Three UI snapshot contracts cover copied scene
storage, validation/alias/capacity failure without partial publication, and
invalid-view rejection during input dispatch. They extend the initial 50-case
migration described below. The additional `ui_caret` contract covers Unicode
scalar boundaries, invalid positions and preserved snapshot carets. All checks
execute as original Sotlas programs. Grid contracts additionally validate
coverage, balanced tracks, gaps, geometry limits and rejected layouts.

The initial suite contains 50 cases: 36 positive programs, ten compiler
rejections and four arithmetic-fault cases. JSON parsing, construction,
traversal/re-emission and unsigned byte/word division are covered. The exhaustive
byte-division loop itself runs in Sotlas, including all 65,280 nonzero-divisor
operand pairs. [Migration mapping](MIGRATION.md) records the replaced tests.

## GitHub Actions

The `Sotlas tests` matrix runs on Linux, Windows and Intel macOS, with no Python
setup or invocation in that job. It consumes native compiler artifacts from the
bootstrap job. Bootstrap production still uses the existing Stage-0 producer;
this migration does not claim the entire repository or seed production has
become Python-independent.

Native seed production now starts alongside reference jobs, so the Sotlas test
matrix does not wait for the long Python matrix. Reference checks remain active
and still contribute to the overall workflow result; no failing gate was waived.

Each platform publishes a job summary, source-linked failure annotations, a
JUnit XML file and per-case logs. GitHub displays the named Sotlas jobs and their
summary; JUnit is an exported report, not a claim of built-in GitHub JUnit rendering.
The report artifact is named `sotlas-tests-linux`, `sotlas-tests-windows` or
`sotlas-tests-macos`.

This is separate from language statistics. GitHub's
[Linguist catalog](https://github.com/github-linguist/linguist/blob/main/lib/linguist/languages.yml)
does not currently register Sotlas. The repository's Rust highlighting fallback
does not make the files Rust code or register a new language. This change neither
hides Python files from statistics nor relabels them as Sotlas.

## Add a case

Write an original Sotlas source in `cases/`, with `pub fn main_entry()->u32`.
Use zero for success and nonzero values for failed checks, then add one manifest
row. Keep IDs lowercase ASCII letters/digits/underscores and use the matching
`cases/ID.sotlas` path. Native test additions should follow this source-first
path instead of adding another Python-generated program.

Local migration validation passed all 50 cases on native Linux and Windows
compilers. Deliberately failing programs also produced a failing gate and JUnit
failure on both hosts. Intel macOS and the new Actions wiring await CI.

The tensor delivery expanded the suite to 58 cases. Two Sotlas programs cover CPU tensor row
reductions/broadcasting, including numerical edge cases, empty dimensions,
range/shape/alias rejection and output preservation. Fresh installed SDK
verification passed all 58 cases on Windows and Linux for that delivery;
the complete three-host matrix subsequently passed CI #1399. See the
[tensor contract](../../../docs/native_tensor_ops.md) for the exact API scope.

Six [CSV contracts](../../../docs/native_csv.md)
cover reading, quote decoding, writing, metadata/range/alias rejections and
all-byte round trips.

Three
[pattern guard contracts](../../../docs/native_pattern_control.md#guards) check
success and fallback paths, loop cleanup, Boolean typing and ownership.

Three cases cover `while let ... else` completion. They check exhaustion,
guard failure, defer order, early exits,
outer loop jumps and rejection of out-of-scope bindings and jumps.
Three additional cases cover ordinary
`while ... else`, including condition evaluation, cleanup, early exit and
rejection of non-Boolean conditions and jumps without a target.
Three cases cover `for ... else`. They
exercise range and array exhaustion, the inclusive integer limit, cleanup
and explicit breaks, and reject invalid range types and escaped bindings.
Three cases exercise indexed array iteration
and reject writes to the index or two bindings on numeric ranges.
Four cases cover `array_len::<[T; N]>()`.
They verify literal and named dimensions and reject scalar queries, oversized
arrays and unknown element types.
Three cases exercise dimensions derived from
`array_len`, including forward references, cycles and invalid element layouts.
Three cases cover `?` across results whose errors are fixed arrays. They check
tag remapping, named lengths, payload copies before cleanup and rejection of
incompatible lengths or element types. Four unit-result cases exercise
statement `?`, error tag remapping, deferred cleanup, and rejection of unit
values in bindings, incompatible errors and tag-only enums. Five bit-access
cases cover unsigned extraction and reject runtime bounds, reversed ranges,
out-of-width indices and signed operands. Three `.strand` cases cover eight-byte
reversal, composition with the other accessors and rejection of signed input
and assignment. Six `probe` cases cover normal execution, trapping, invalid
conditions, owner consumption and message syntax. Eight `gate` cases cover
short-circuit evaluation, scoped execution, control flow and cleanup, traps,
and invalid types, ownership, scope and syntax. Five `quench` cases cover
nested and empty blocks, cleanup, scope, raw pointers and syntax. The suite
also covers exhaustive `discern` statements, qualified and relative enum
variants, guards, payloads and invalid selectors or variants. Six `pulse`
cases cover all fence orders, default syntax, cleanup and malformed
statements. Seven `mould` cases cover module constants and layout checks,
false or non-constant assertions, non-boolean predicates and invalid
block statements. Seven `comptime` cases exercise constant expressions,
layouts, nested evaluation, runtime captures, overflow and required
parentheses. Eight `mesh` cases cover aligned fields, actual addresses,
nested arrays and static storage, and invalid alignments or fields. The
suite also checks `pivot` at both native widths, including successful
and failed exchanges, misalignment traps and invalid operands. Eight static
address cases cover scalar reads and writes, local shadowing and rejected
casts. Nine atomic access cases cover 32- and 64-bit loads and stores,
misalignment traps, and invalid pointers, widths and values. Ten atomic
update cases cover the previous value returned by exchange, addition and
subtraction, arithmetic wraparound, compare-and-swap success and failure,
misalignment traps and invalid calls. Checked byte views, byte subslices, and
zero-copy CSV tests exercise typed bounds, forbidden escapes and decoded fields.
Subslice cases check half-open bounds, omitted endpoints, empty views, decoded
literal byte counts, evaluation order and range traps.
Scoped resource tests exercise release functions, associated functions
and consuming receivers across lexical exits and propagated errors.
Strided range and array tests cover both directions, signed and unsigned
limits, snapshot indices, pattern filters, cleanup, invalid magnitude
traps and type errors. Destructuring declarations cover exhaustive and
guarded bindings, scope, propagation, loop jumps, ownership and cleanup.
Simultaneous assignment covers rotations, scalar and record swaps, indexed
destinations, overlapping writes, compound operations, failure propagation,
deferred stores and rejected type, ownership and arity mismatches.
Post-test loops cover first entry, predicate polarity, short-circuiting,
guarded patterns, nested jumps, cleanup, propagation and invalid scopes.
Word operations cover every byte value and byte rotation distance, wider
boundary values, constant evaluation, operand order and error propagation.
Unsigned arithmetic tests compare all 65,536 byte pairs against wider
calculations, check high products and limits up to 64 bits, and distinguish
constant rejection from runtime traps.
Byte queries cover UTF-8 offsets, embedded zeros, empty and overlapping
patterns, array and slice bounds, evaluation order, error propagation and
invalid operands. A packed-bit reference checks all 3,937 pairs of binary
texts up to six bytes and patterns up to four.
Local byte views cover aliasing, nested subslices, lexical scope, checked
indexing, evaluation order, deferred calls across propagation and rejection
of mutation and escapes. Conditional view contracts check lazy branch
evaluation, forwarding, read-only projections and traps at the view boundary.
Byte view loops cover current-byte reads after source mutation, indexed and
strided traversal, pattern guards, empty views, deferred work, early exits and
invalid inputs. Unicode scalar queries check each of the 65,536 two-byte
inputs, the UTF-8 width boundaries, malformed sequences, embedded NUL, byte
offsets and the order of operand evaluation across error propagation.
Scalar slice contracts cover element stride and type mismatches, indexed
iteration, caller-owned return descriptors, conditional provenance, return
escapes and transfer conflicts with live or temporary slice loans.
Mutable slice contracts cover bounded writes, nested exclusive reborrows,
alias conflicts in blocks and calls, and return escapes. Record slice
contracts cover layout, iteration, by-value reads, nominal type checking and
rejection of pointer-bearing records. Slice provenance contracts also cover
disjoint call ranges, immutable split points, mutable returns with multiple
possible origins and nominal record replacement. Slice field contracts cover
reads, writes, forwarding, disjoint sibling fields and lexical reborrowing.
Additional cases cover rebinding to a second allocation, preserving earlier
read-only snapshots and returning records with shared or exclusive views.
Guarded ranges test symbolic ordering of arithmetic expressions and retain
runtime bounds checks. Resource views exercise checked scalar reads and
reverse, exactly-once per-element cleanup on return and error propagation.
Negative cases reject invalid escapes, conflicting loans, resource copies
and mutation through a read-only resource view. Nested cleanup checks reverse
order and the dynamic drain checks invalidated views, cleared storage and
heap release. Dynamic buffer batches are reclaimed on return and error
propagation. Alias tests cover mixed permission results, common guard facts
inside loops and calls that preserve the bounds of the passed view.
Heap cleanup contracts check reverse destruction, heap release, and traps on
layout mismatch. Alias contracts check mutable loop endpoints, intervening
writes, address escape and all possible origins of an internal call.
Checked calls validate overlap at runtime after updates to escaped endpoints
and reject conflicts with existing lexical loans. Nested owned records cover
single transfer, reverse cleanup, error propagation and rejected extraction.
The suite has 477 contracts.

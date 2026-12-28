# Native roadmap checkpoint

**Date:** 2026-10-21
**Repository:** [HPinho/sotlas_dev](https://github.com/HPinho/sotlas_dev)  
**Scope:** the Sotlas-written native compiler and the public preview.

The master phases describe language capabilities. The sovereignty track asks
which of those capabilities work through the Sotlas-written toolchain. A
completed bounded reference contract does not establish complete native parity.
This checkpoint reports executable deliveries and remaining gates separately.

## Verified CI baseline

[CI #1539](https://github.com/HPinho/sotlas_dev/actions/runs/51942588679)
passed for `fd75705a330b2a412eda824f019d90199e9aa410`.

Compiler builds can read up to 3 MiB of project source. The single-file
`--compiler` and `--compiler-object` modes use the same bound as the hosted
bootstrap producer. Ordinary native programs have a 2 MiB source limit.

At the start of each delivery, check the full CI workflow for pushes to
`main`. Use the newest commit on the main branch with a successful full
run as the baseline. Record its SHA and run link here in the next delivery.
A failed, cancelled or incomplete run leaves the previous baseline in place.
Review the entire diff from that baseline, including any intervening fixes.

For compiler changes, run the native contracts, self-hosting tests and
the affected Stage 1 frontend closure tests before pushing. When a capacity
changes, test the previous boundary, the new maximum and the first rejected
input. Check that a failed build leaves no output object.

Before pushing a native language change, run the affected execution and
rejection tests, including existing negative cases for any newly supported
syntax. When a documentation change adds a `sotlas` code fence, classify it
in `docs/public_snippets.json` and run the same local inventory gate as CI:

```text
python -m unittest discover -s tests -p test_sotlas_reality_gate.py
```

## Delivered native blocks

| Block | What a developer can do |
| --- | --- |
| Embedded ABI | Check actual integer signatures across independently compiled ELF objects |
| Static libraries | Create deterministic libraries and resolve needed members, including transitive/cyclic imports |
| Executable targets | Link the same integer modules into ELF, Windows PE and static Intel Mach-O executables |
| Source-list builds | Compile units independently and build a library/application in one native command |
| Source-list integrity (SV8.88) | Reject duplicate input paths and byte-exact destination collisions with source/library files or manifests before publishing artifacts |
| Lexical path integrity (SV8.89a) | Normalize dot/parent components, repeated separators and Windows ASCII path case before native source-list duplicate and artifact checks; OS file identity remains open |
| No-clobber output mode (SV8.89b) | Create native library/executable artifacts with OS-exclusive creation so pre-existing files, hard links and symlink names are not truncated by opt-in source-list builds |
| Linux file identity (SV8.89c1) | Compare actual Linux x86-64 device/inode metadata for source/library duplicates and output collisions through hard links and symlink aliases, without Python or C |
| SV8.89c1 CI #1291 repair | Keep the native preflight file-identity gate and return 10 for protected `-new` output collisions vs 1 for invalid/duplicate inputs; CI matrix must validate the new repair commit |
| Windows file identity (SV8.89c2a) | Typed native Win32 handle metadata and 64-bit file IDs in the Windows source-list preflight; preserve Linux device/inode and reserve separate Darwin verification |
| Intel macOS identity (SV8.89c2b repair) | Correct legacy fstat(189) / 64-bit inode layout mismatch by using native XNU fstat64(339) with verified same-inode and distinct-inode gates; CI #1294/#1295 failed and repair awaits verification |
| Linux atomic source-list publication (SV8.89c3a) | Opt-in same-directory O_EXCL staging, full write/close and Linux rename(82), with unlink(87) on failed publish; preserve existing output until commit, no fsync durability guarantee |
| Intel macOS atomic publication (SV8.89c3b1) | Native XNU rename(128)/unlink(10) adapters and opt-in same-directory O_EXCL staging for library/ELF/PE/Mach-O; no crash-durability claim, awaiting CI |
| Inline record arrays | Store pointer-free record arrays inside structs and initialize, read, mutate, copy and return supported containers |
| Static record data | Serialize constant record configurations, including nested arrays, directly into native data/BSS and use them from native code |
| Global record tables | Declare initialized record lists/repetition, read indexed entries, copy elements and update mutable tables through checked native accesses |
| Match values | Select scalar, nominal enum and POD record results; destructure nested tagged payloads with exhaustive combinations of field filters; use scoped bindings, ranges, grouped/nested alternatives, named record fields, float patterns and value blocks; merge exclusive moves and cleanup |
| Array payloads | Store bounded scalar/record arrays directly in enums; construct, copy, pass/return and capture them; read named exclusive/borrowed POD subjects without consuming their owner |
| Array patterns (SV8.90) | Destructure embedded arrays with exact lists, prefix/suffix rest, filters and typed captures; prove combination coverage and preserve guards/cleanup |
| Array subjects (SV8.91) | Match stored arrays directly, snapshot all elements before guards, capture whole arrays independently and match extracted captures again. Use `for match` to filter and destructure fixed-array items within a loop. |
| Strided iteration | Traverse integer ranges and fixed arrays in either direction with a runtime step. Preserve original indices, pattern guards, cleanup and loop completion. See [iteration rules](native_array_iteration.md). |
| Destructuring declarations | Bind records, arrays and enum payloads for the remainder of a block. Use guarded patterns with a checked failure exit. See [pattern bindings](native_pattern_control.md#destructuring-declarations). |
| Simultaneous assignment | Swap scalars and POD records, update fields and indexed elements together, and propagate errors before pending stores. See [evaluation order](native_numeric_projection.md#simultaneous-assignment). |
| Post-test loops | Run a body before testing a boolean or guarded pattern with `repeat`, `while` and `until`. The optional completion block distinguishes natural termination from a break. See [post-test loops](native_pattern_control.md#post-test-loops). |
| Fixed-width word operations | Count bits and runs, reverse bits, swap bytes and rotate unsigned words from 8 to 64 bits in constants and runtime expressions. See [word operations](native_bit_access.md#fixed-width-word-operations). |
| Unsigned arithmetic | Choose saturating or strict arithmetic, extract carries, borrows and high products, and compute overflow-safe means and distances. See [overflow rules](native_bit_access.md#unsigned-arithmetic-and-overflow). |
| Array results (SV8.92) | Select bounded POD arrays into typed locals or declared inline fields/payloads; preserve independent copies, branch evaluation and pre-defer result capture |
| Internal array ABI (SV8.93) | Pass and return bounded POD arrays by value, with independent parameter copies, recursion, stack arguments, pre-defer returns and direct returned-array match subjects; foreign/separate-object signatures remain unsupported |
| Owned array ABI and resource batches (SV8.94) | Transfer exclusive POD arrays, forward no-escape borrows and reserve deferred observers; preflight collective resource claims and transfer lexical suffixes without refcount changes |
| Whole-array updates (SV8.95) | Replace bounded mutable arrays/fields/globals from stored, literal, call and contextual values; stage before publication and reinitialize definitely moved exclusive arrays |
| Composed data models (SV8.96) | Resolve finite mixed record/enum/array dependencies, pass and match those values, retain POD ownership checks and serialize nested tagged static data; execute the event-pipeline example |
| Structured error propagation | Use `?` between concrete results with different success types and matching error fields, including multiple scalars, POD records, enums and fixed arrays. See [the error composition contract](native_error_composition.md). |
| Byte subslices | Pass a half-open range from a fixed byte array, an existing byte-view parameter or a string literal to an internal `&[u8]` parameter. The native compiler checks bounds and constructs a borrowed descriptor. |
| Local byte views | Bind a string literal, a fixed byte array, an existing view or a checked subslice to an immutable local with explicit type `&[u8]`. Chain half-open ranges, read bytes and length, search the view or pass it to an internal byte-view parameter. Aliases refer to the same bytes, so writes through the original mutable array are visible. View bindings cannot be reassigned, converted to raw pointers, or returned. |
| Conditional byte views | Select between two byte sources with an `if` expression when binding a view, forwarding it to an internal function or querying it. Only the selected branch runs, including any range bounds. Read a subview's length or index it directly without naming a local first. These projections yield read-only values, and indexing is checked against the selected view's length. |
| Byte view iteration | Use `for` or `for match` on borrowed views, checked subslices and string literals. The loop fixes the view's bounds at entry and reads each byte at the time it visits it. Item bindings hold a copy, and optional `u32` indices are relative to the view. Forward and reverse strides, guards, completion blocks and deferred work use the existing loop rules. |
| Byte comparisons | `bytes_len!` returns a byte count. `bytes_equal!`, `bytes_starts_with!`, `bytes_ends_with!` and `bytes_contains!` return booleans. Operands may be string literals, fixed byte arrays, borrowed byte parameters or checked subslices. Embedded zero bytes count as data. |
| Byte searches | `bytes_find!` and `bytes_rfind!` return the first and last byte offsets relative to the supplied view, or the maximum `usize` on a miss. `bytes_count!` counts non-overlapping matches from the left. An empty pattern matches at both ends and counts as zero occurrences. The compiler emits the loops directly and evaluates each operand once, left to right. |
| Unicode scalar queries | `utf8_valid!` validates a byte view. `utf8_count!` counts Unicode scalars. `utf8_scalar_at!` returns a scalar value and `utf8_offset_at!` returns its byte offset relative to the view. Both take a zero-based scalar index of type `usize`. Numeric queries return the maximum `usize` on malformed UTF-8 or a missing index. A successful query validates the whole view and includes embedded NUL as a scalar. |
| Read-only scalar slices | Internal signatures and lexical bindings accept `&[T]` for supported integer, boolean and floating-point elements. Lengths and bounds count elements. The compiler checks element identity before calls, conditional selection and binding and applies the element stride for indexing and subslicing. Byte and UTF-8 queries require `u8` elements. |
| Slice return lifetimes | Internal functions can return borrowed scalar slices derived from slice parameters or string literals. Caller-owned descriptors preserve the backing address and length. Return provenance follows local aliases, subslices, both arms of a conditional and slice-returning calls. The compiler rejects returns that can point into local storage or a by-value array parameter. |
| Exclusive arrays with shared slice loans | Read-only slices can borrow scalar `sole` arrays. Lexical loans prevent transfer of the owner until the borrowed binding leaves scope. The compiler checks overlapping call arguments and keeps the owner live through index or subslice evaluation. |
| Mutable scalar slices | Internal parameters and immutable bindings of type `&mut [T]` can write checked elements and form lexical reborrows. Simultaneous loans can use provably disjoint ranges. The checker follows immutable slice aliases, composes literal offsets and checks each arm of a conditional range. An ordering comparison in an enclosing true branch can prove separation for matching immutable endpoint expressions, including unsigned arithmetic. Bounds are still checked at run time. |
| Mutable slice result origins | An internal function can return a verified reborrow of a compatible mutable slice input. The caller conservatively retains the compatible origins through result bindings and forwarded calls. Returns rooted in local arrays and read-only results derived from mutable inputs are rejected. |
| POD record slices | Borrow arrays of pointer-free records, index them using the record layout, copy elements by value and return a view with proven backing storage. Mutable views can replace whole records. The compiler checks nominal element identity, including records with identical field layouts. |
| Slice fields in records | A mutable carrier binding can narrow a field or switch to a view that lives through its remaining scope, including an earlier alias or a later plain array in the same block. The compiler retains all potential backing loans. A sole mutable field can switch allocations. Internal functions can return locally constructed records with shared views or disjoint mutable views derived from compatible inputs. Every possible replacement of a returned field must also outlive the call. |
| Resource element views and cleanup | Use `&[sole T]` to read scalar fields of a pointer-free record in an owned array. A consuming `using` destructor can walk matching leaves in nested records and fixed arrays in reverse order. The compiler reserves the owner until scope exit, including propagated errors. Heap-backed vectors expose `native_vector_take_last` for an explicit deferred drain that removes an element and invalidates old views before the caller disposes of it. |
| Separate slice ABI | `@slice_abi` can return records containing shared and disjoint mutable scalar slices together. Shared fields may borrow shared inputs or literals. Mutable fields borrow compatible exclusive inputs. Independently compiled units must agree on the complete layout and permissions. See [native module builds](native_module_builds.md#separate-slice-abi). |
| Dynamic buffer batch cleanup | `NativeOwnedBufferBatch` owns a variable number of buffers of run-time sizes in the bounded native pool. A `using` declaration runs its typed destructor on scope exit and propagated errors. The destructor releases initialized buffers in reverse order and returns the batch slot to the pool. |
| Unit result variants | Use `?;` for fallible work without a success value, or propagate a unit error across results with different success payloads. See [the unit variant contract](native_error_composition.md#results-with-a-unit-variant). |
| Native bit access | Read inclusive bit ranges and individual bits with [`.slit` and `.notch`, and reverse byte order with `.strand`](native_bit_access.md). |
| Native probes | Check boolean invariants with [`probe`](native_probe.md). |
| Native hardware guards | Require a boolean precondition before entering a [`gate` block](native_gate.md). |
| Native memory ordering | Issue x86-64 store and full fences before a [`quench` block](native_quench.md). |
| Native enum dispatch | Require exhaustive enum patterns with [`discern`](native_discern.md). |
| Native ordered fences | Select an x86-64 acquire, release or full fence with [`pulse`](native_pulse.md). |
| Native static assertions | Check module constants and layouts with [`mould`](native_mould.md). |
| Native constant expressions | Fold scalar expressions explicitly with [`comptime`](native_comptime.md). |
| Native physical records | Specify field alignment with [`mesh`](native_mesh.md). |
| Native atomic compare-and-swap | Update a scalar atomically with [`pivot`](native_pivot.md). |
| Native static scalar addresses | Read, write and pass [addresses of named scalar statics](native_static_addresses.md). |
| Native atomic operations | Load, store, exchange, add, subtract and compare-and-swap on aligned 32-bit and 64-bit words with the [native atomic primitives](native_atomic_access.md). |
| Native resource acquisition | Attach a consuming function, associated function or receiver method to a lexical [`using` binding](native_scoped_resources.md#compiler-managed-acquisitions). |
| Native UEFI boot | Build an [EFI application](native_kernel_uefi.md) that loads a separately linked Sotlas kernel, exits boot services and initializes the physical page allocator from the firmware map. |
| Native process foundation | Load [two independent Sotlas ELF programs](native_kernel_processes.md), preempt or yield between them, sleep and receive messages with PIT deadlines, and reclaim a faulted task before resuming its peer. |
| Native block device driver | Use [VirtIO block storage](native_kernel_virtio.md) over legacy PCI port I/O or modern PCI MMIO. The kernel can select a device, read protected media, write and flush sectors, handle I/O errors and recover from an interrupt timeout. |
| Native filesystem | Discover FAT16 partitions on MBR and GPT disks, recover from a damaged primary GPT, resolve [FAT16 short-name paths](native_kernel_fat16.md), and read fragmented files over either VirtIO transport. |
| Disk-backed user programs | Select a Sotlas ELF with `/boot/start.cfg` on [FAT16](native_kernel_fat16.md), run it in ring 3 with writable statics and checked serial input and output, and reclaim its process pages on exit. |

See the [ABI](native_embedded_abi.md), [libraries](native_static_libraries.md),
[targets](native_library_targets.md), [module builds](native_module_builds.md)
and [record arrays](native_record_array_fields.md) contracts for precise limits.
Static record storage has its own [constant-data contract](native_static_records.md).
Global record arrays are covered by the [table contract](native_static_tables.md).
Scalar match values have a [CFG execution contract](native_match_values.md).
The expanded [POD match release profile](native_match_release_profile.md) records
implemented boundaries. The [payload contract](native_match_payloads.md) covers
constructors, transfer and destructuring; resource runtime dependencies remain open.

## Sovereignty status

| Area | Executable evidence | Remaining work |
| --- | --- | --- |
| Frontend/IR | Native compiler sources rebuild; scalar/record/structured CFG forms, inline arrays and tagged POD payload matches execute | Full canonical acceptance/rejection parity, generics, general resource enums, strings/slices/errors and remaining forms |
| Ownership | Bounded exclusive POD transfers, internal borrows and scoped resource runtime contracts; new POD array containers keep move/borrow checks | General resource payloads, integrated ARC/drop generation, lifetimes/escapes and all domain combinations |
| Backend/linker | Own x86-64 machine emission, objects, regular archives and three executable formats for documented profiles | General aggregate/pointer/foreign signatures, dynamic linking, optimizations/debug/unwind and other promised targets |
| Native tools | Source lists, independent units, native archive/application builds and native seed self-build scripts | Complete module/package resolution, namespace/visibility/mangling, essential tooling and installed CLI parity |
| Bootstrap | A supplied native seed recompiles original compiler sources; next generations prove byte identity for the native profile | Compiler-wide feature parity, final-profile reconstruction and first-seed/distribution independence |

Stage 2/3 identity is real for the implemented profile. It does not imply that
the native compiler accepts the entire master specification. Python/C remain
in hosted bootstrap, reference/tests and parts of the broader tooling until
their replacements pass the corresponding gates. The native post-seed build
path can already operate with host tools absent from PATH.

No whole-roadmap percentage is assigned here: the outstanding items have very
different scope, and a count of small subcontracts would misrepresent closure.
The [native checklist](sotlas_native_frontend_ownership_checklist.md) retains
open parent items while marking the completed executable subsets.

## Public preview status

| Launch gate | Current state | Required before closing it |
| --- | --- | --- |
| P1 application core | Native terminal calculator core and execution gates exist | Confirm the release-platform matrix and installed package behavior |
| P2 platform | Initial Windows window/drawing/input/resource path exists | Finish documented scale/focus/Unicode/error-path coverage |
| P3 UI | Initial declarative components, GUI calculator and UTF-8 labels exist | Close component/storage lifetime and failure-handling contracts |
| P4 examples | Terminal, GUI, independent modules and record-table examples are available | Audit reproducible release instructions, including the declared kernel profile |
| P5 installation | Native seed/build/distribution work exists | Prove the complete advertised installed workflow without mandatory Python/C |
| P6 certification | CI gates exist for compiler, artifacts and preview pieces | Certify one release candidate against the published support matrix |

This does not declare the preview ready for release. Its six launch gates are
tracked in the [preview roadmap](preview_launch_roadmap.md).

## Next closure priorities

### Strings and slices in the native frontend

Seven of the eight capabilities tracked here have executable contracts.

1. [x] Borrowed byte parameters, length and checked reads.
2. [x] Checked half-open subslices.
3. [x] Comparison and search over byte views.
4. [x] Lexical immutable byte view bindings.
5. [x] Conditional view selection and direct reads from subviews.
6. [x] Iteration over byte views with indices, strides and patterns.
7. [x] Unicode scalar queries over native byte-backed text.
8. [ ] General slice types, ownership and lifetimes across storage and returns.
   - [x] Read-only scalar slices with checked layout, indexing and subslicing.
   - [x] Lexical read-only loans of exclusive scalar arrays.
   - [x] Internal slice returns with provenance through aliases and calls.
   - [ ] Mutable slices, exclusive reborrowing and general alias analysis.
     - [x] Checked scalar writes, lexical reborrows and call-argument conflicts.
     - [x] Call splitting with constant ranges or a shared immutable pivot.
     - [x] Mutable returns with one or more compatible sources, including forwarding through calls.
     - [x] Disjoint lexical loans through immutable aliases, composed literal ranges and conditional selections.
     - [x] Symbolic disjointness from guarded ordering of matching immutable expressions, including unsigned addition, subtraction and multiplication.
     - [x] Facts in both conditional branches and after an earlier guard that exits its block path.
     - [x] Facts common to alternative guard paths, immutable loop guards, and range forwarding through calls that return a slice input unchanged.
     - [x] Fresh loop guards for mutable, unaliased endpoint locals and conservative range unions for all compatible origins of a returned mutable slice.
     - [x] Explicit `checked_slice_call` checks evaluated byte ranges after escaped endpoint updates and before handing simultaneous views to an internal function. Any pair with a mutable view must be disjoint. Lexically active loans are still checked statically.
     - [x] The same range check applies to separately compiled `@slice_abi` void functions with scalar slice arguments. The linker still checks the slice ABI signature, and overlapping arguments trap before entering the callee.
     - [x] Checked calls also accept pointer-free record slices and interleaved scalar values. The byte-range check uses the full element stride, including layout padding. Scalar arguments do not participate in the range comparisons.
     - [x] `native_foreign_ranges_disjoint` validates raw half-open ranges in bytes for explicit use at pointer call sites. It rejects nonempty null ranges and address overflow. Allocation validity, lifetime and callee effects remain caller obligations.
     - [x] A typed slice binding or its element cannot be converted to an untracked raw address. The compiler checks the call graph of a `@slice_abi` provider for unchecked foreign declarations. Version 2 linker symbols require both sides to use the verified provider contract.
     - [x] A fixed array with an exposed raw address cannot back a safe slice when its statically resolved call graph reaches an unverified boundary. This includes recursive calls, pointer-to-integer forwarding and either order of slice creation and foreign calls. Verified local code with a closed call graph can still use both views.
     - [ ] General effect and alias summaries for calls without a verified contract, including foreign pointer provenance and alias state across arbitrary control flow.
   - [ ] Slice elements with aggregate or resource layout, stored slice fields
     and lifetimes across separately compiled modules.
     - [x] Read-only and whole-element mutable slices of pointer-free records.
     - [x] Reassignment between live allocations and aliases, including lifetime checking for all replacements of returned fields.
     - [x] Internal record returns with shared fields or several disjoint mutable fields backed by compatible input slices.
     - [x] Versioned slice signatures, return origins and pointer-free record element layouts across separate modules.
     - [x] Versioned layout and caller-owned return storage for records carrying shared or exclusive scalar slices across separate modules.
     - [x] Read-only resource element views and automatic per-element execution of a `using` destructor on normal scope exit and error propagation.
     - [x] Destruction of matching resource leaves in nested records and fixed arrays, plus explicit draining of dynamic vector storage.
     - [x] Lexical owned records may select consuming cleanup methods by leaf type. Every explicit `sole` leaf must provide the selected method with a consuming receiver and a void result.
     - [x] Fallible construction of lexical owned records rolls back the leaves already acquired on a propagated error. This form acquires every owned leaf with `?` in field declaration order. Completed construction uses the ordinary `using` cleanup.
     - [x] Mixed shared and exclusive record returns, including separate modules, with loans retained by permission.
     - [x] Automatic typed cleanup of variable-length buffer batches in the native pool.
     - [x] Deferred typed element destructor dispatch for heap-backed vectors of pointer-free records.
     - [x] Unsafe heap-vector draining can select heterogeneous consuming methods with `drop_heap_elements(vector, Record, method)`. The vector must contain initialized values of the declared layout. The drain removes only committed elements and runs their nested cleanup in reverse order, including on error propagation.
     - [x] Scoped nested ownership with explicit `sole` fields. A fresh record registered by `using` consumes its incoming owners and destroys the matching leaves in reverse declaration order on scope exit or propagated error.
     - [x] `heap_owned` in a lexical `using` binding publishes a fully initialized record into an atomically claimed heap slot and releases it after nested cleanup. Failed field acquisition rolls back before publication. Pool exhaustion destroys the completed value and runs active cleanup before trapping. Import `sotlas::runtime::owned_heap` for the pool of 32 reusable slots. It supports records up to 1024 bytes with alignment up to 8.
     - [x] Lexical heap bindings can adopt a compatible `sole` value, a factory result declared `sole`, or a successful record payload unwrapped with `?`. An ordinary resource cleanup runs before the heap slot is returned to the pool. Factory errors propagate before claiming a slot.
     - [x] `NativeHeapWords` is a transferable `sole` heap owner for up to 128 `u64` elements. Functions can return it, forward it by move and close it explicitly outside `using`. The runtime checks bounds and allocation generation without exposing the backing address. Reallocated elements start at zero.
     - [x] `native_heap_words_resize` consumes the pointer-backed owner and returns the replacement. Allocation failure returns the original owner, including its contents. Growing zero-initializes the new elements.
     - [x] `heap_pack` transfers a pointer-free `sole` record into an opaque `NativeHeapBox` and accepts a consuming cleanup function for allocation failure. The box can move through calls and returns. `heap_unpack` consumes the box, checks the project-local nominal type, restores the owner and releases the heap slot.
     - [x] A fresh pointer-free record with nested `sole` fields can be packed with a consuming method selector. Unpacking such a record requires a verified `using` cleanup. `heap_dispose` consumes an unopened box, validates its nominal type and runs nested destructors before freeing its slot. A `defer heap_dispose` takes ownership at registration and runs on both normal return and propagated error.
     - [x] A box keeps its original destructor through owning bindings, calls and returns within one native project. The live owner drops the payload and releases the slot at scope exit, including propagated errors and loop exits. Moves, explicit unpacking and disposal leave the previous descriptor empty. A temporary created while evaluating call arguments is cleaned up if a later argument propagates an error before the call starts.
     - [x] Boxes preserve owning `NativeHeapWords` allocations and nested owning word buffers. The allocator keeps addresses private and checks generations. Packing selects the verified word cleanup, and unpacking requires a consuming `using` cleanup. Borrowed raw pointers are rejected as box payloads.
     - [x] `@box_abi` supports owned box parameters and returns between independently compiled x86-64 modules. Its link signature encodes ownership and checks the descriptor layout. The object-local callback handles both dropping a payload and releasing its slot after a successful typed open.
     - [x] `NativeOwnedBytes` owns a private heap pointer. User records can own these buffers in `sole` fields and pack them with verified cleanup. Typed openings install cleanup for restored buffers and nested records. The compiler rejects handle construction outside the allocator, pointer escape, and use after move.
     - [x] Independently compiled modules can open boxes with matching declared module name, nominal type, and layout. Enum descriptions include variant names, discriminants and each payload's storage and recursively described types. A mismatched namespace, discriminant or payload layout traps before payload access.
     - [x] Native pool allocations can use a `sole *mut u8` owner. Named bindings, calls and returns transfer cleanup. Unconsumed owners run cleanup on scope exit and error propagation. `using native_owned_record_release` can also scope the owner explicitly. `direct *mut u8` parameters borrow it for read-only dereference without taking ownership. A typed `@box_abi` boundary can transfer or borrow the pointer across native objects. The importing object returns the allocation to the original runtime pool through `native_owned_raw_release`. Pointer copies, arithmetic that could escape the borrow, and use after move are rejected.
     - [x] Native pool ownership also accepts pointers to signed and unsigned fixed-width integers, `usize`, `isize`, `f32` and `f64`. A wider allocation starts with an explicit unsafe cast of a pool allocation with a literal size large enough for the pointee. Typed native imports encode the pointee separately from its ownership role.
     - [x] Windows pages acquired via `VirtualAlloc` use a lexical `using native_foreign_page_release` owner. The compiler rejects transferring this owner out of scope or pairing it with the pool's release function. Cleanup checks the paired `VirtualFree` call.
     - [x] An enum variant can own a native pool pointer or a `NativeOwnedBytes` buffer. Fresh constructors can be packed into boxes. A typed `using .close` binding can restore a resource enum across objects and drop only its active variant. Tags can be matched with ignored resource payloads.
     - [x] Within one compilation unit, a native pool owner can point to a pointer-free record. Lowering checks the literal allocation size against the computed record layout. Ownership moves on return, and a checked `direct` parameter reads the pointee without taking ownership.
     - [x] A Windows `NativeForeignPage` can move in a heap box across calls and returns in one PE image. Implicit box cleanup and typed opening both use the paired `VirtualFree` operation. Construction stays inside the runtime allocator.
     - [x] Functions with a checked raw or box ABI borrow reject reachable calls to unchecked foreign declarations, including through local helpers. Independently compiled native borrowers can use a checked import whose signature is enforced by the linker. The version 3 symbol is required for box borrows, so older providers cannot satisfy the checked import.
     - [ ] Link-time identity for raw aggregate pointer layouts, independently linked Windows allocator providers, general foreign allocator and FFI effect contracts, moving resource payloads out of enum patterns, and box storage in enclosing aggregates.

### Remaining priorities

1. Expand native language values: strings/slices, payload enums and error paths
   with concrete source-to-machine-code execution gates.
2. Integrate ownership/runtime operations for resource-bearing values, including
   cleanup across returns, branches, loops and deferred work.
3. Carry semantic module contracts into the independent-module path; complete
   visibility and package resolution before claiming general separate compilation.
4. Preserve green Linux #1297 and validate Intel Darwin staged replace in
   SV8.89c3b1. Next implement Win32 native staged publication (SV8.89c3b2),
   followed by fsync/metadata preservation and handle-backed race closure.
5. Close the installed preview and release-platform gates against the actual
   shipped compiler, runtime, examples and extension.

Latest local validation for each delivery and its remote-certification limits
are recorded in the [sovereignty roadmap](sotlas_sovereignty_roadmap.md).

# Native comptime expressions

Write `comptime (expression)` where a native scalar value is expected.
The compiler folds the expression using its checked constant evaluator
and emits the resulting value. For example, `let value: u32 = comptime (6 * 7);`
initializes the binding with the constant `42`.

The native expression form supports integer, boolean and floating-point
results, scalar module constants, layout queries and nested constant
expressions. A declared destination type supplies the width and signedness
when the expression needs context.

Runtime calls, parameter captures and local storage references are rejected.
A local binding or parameter shadows a module constant inside a
`comptime` expression. The constant evaluator rejects signed overflow
and integer division by zero, and wraps unsigned arithmetic at the
destination width.

The [native contracts](../tests/native/contracts/manifest.txt) cover the
expression form. Use [`mould`](native_mould.md) for module-level assertions.

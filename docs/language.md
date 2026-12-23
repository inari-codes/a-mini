# Language reference

## Source and statements

Files conventionally use the `.mini` extension. A statement ends at a newline.
Use `#` for comments. Indentation is conventional and blocks end with `end`.
Identifiers contain letters, digits and underscores and cannot start with a digit.
Language keywords are case-insensitive. Variable and function names are
case-sensitive.

```mini
# Assign a value, then update it
set score to 10
set score to score + 5
say score
```

## Values

| Kind | Examples |
| --- | --- |
| Integer | `0`, `42`, `-7` |
| Float | `3.5`, `-0.25` |
| String | `"hello"`, `"line\nnext"` |
| Boolean | `true`, `false` |
| Empty value | `null` |
| List | `[1, "two", true]` |
| Map | `{"name": "Ada", "score": 10}` |

Strings use double quotes. Escape quotes and backslashes with `\"` and `\\`.
Use `\n` for newline and `\t` for tab. Lists and maps can be nested.
Read elements with `items[index]` or `mapping[key]`. List indexes start at
zero and negative indexes count from the end.

```mini
set scores to {"Ada": 10, "Lin": 12}
set scores["Ada"] to 15
say scores["Ada"]
set names to ["Ada", "Lin"]
set names[1] to "Grace"
say names[1]
```

## Expressions

Arithmetic uses `+`, `-`, `*` and `/`. Parentheses group expressions.
The language supports unary minus, comparisons, `not`, `and` and `or`.
Boolean operators short-circuit and require boolean operands.

| Meaning | Comparison |
| --- | --- |
| Equal | `is equal to` |
| Different | `is not equal to` |
| Greater | `is greater than`, `is more than` |
| Less | `is less than` |
| At least | `is greater than or equal to` |
| At most | `is less than or equal to` |

Use `+` to concatenate strings or add numbers. Use `to_string(value)` to
convert a value before joining it to text.

## Conditions and loops

```mini
set score to 15
if score is greater than 10
    say "Passed"
else
    say "Try again"
end

set count to 0
while count is less than 3
    say count
    set count to count + 1
end
```

Conditions must be booleans. A `while` loop checks its condition before each
iteration.

Use `for each` to visit the elements of a list or the characters of a string.
The collection expression is evaluated once. An empty collection skips the body.

```mini
for each name in ["Ada", "Lin"]
    say "Hello, " + name
end

for each letter in "abc"
    say letter
end
```

## Functions

Define a function with `function`, parameter names and a body. Use `return`
to produce a value. A function without a return value produces `null`.

```mini
function greet(name)
    return "Hello, " + name
end
say greet("Ada")
```

Parameters are local to the call. Functions may call other functions and
recurse within the call-depth limit. Calls use parentheses, including when
there are no arguments.

### Types and generics

Annotations are optional. Runtime checks apply to annotated parameters and
return values. Built-in type names include `Number`, `Integer`, `Float`,
`String`, `Boolean`, `Void`, `Any`, `List<T>` and `Map<K, V>`.

```mini
function first<T>(items: List<T>) -> T
    return items[0]
end
say first(["Ada", "Lin"])
```

Type parameters are inferred from arguments. Repeated uses of a type parameter
must agree. Empty collections may provide insufficient information for
inference. Run `amini --type-check program.mini` for an additional static
check. The desktop checker reads imported function signatures when a file
location is available. It can infer simple unannotated return values and
collection element types. Values it cannot determine remain `Any`.

## Modules

Import a file with an alias, then call its functions through that alias.

```mini
import "math.mini" as math
say math.twice(21)
```

Place `math.mini` beside the importing file.

```mini
function twice(value: Number) -> Number
    return value * 2
end
```

Desktop imports resolve relative to the importing file and require read access.
Circular imports are rejected. Android imports resolve to compiled assets.
See [Android](../android/README.md).

Desktop projects can also import installed packages using `pkg:`:

```mini
import "pkg:math" as math
say math.twice(21)
```

This loads `vendor/math/main.mini` relative to the project. Use
`pkg:math/helpers.mini` to select another file. Imports made inside a package
can refer to sibling packages in the same `vendor` directory. Android hosts
currently need their own asset mapping for `pkg:` imports.

## Errors

Catch errors with `try` and `catch`. Use `throw` to raise an error.

```mini
try
    throw "Please enter a name"
catch problem
    say problem
end
```

A runtime error in the protected block also reaches the catch handler. Error
messages include source locations where available.

## Managed files

Use `with` to close a file after the block, including when an error occurs.

```mini
with open("data/message.txt", "r") as file
    say read(file)
end
```

Modes are `"r"` for reading, `"w"` for writing and `"a"` for appending.
Use `write(file, text)` to write. Desktop file access is granted by the host.
See [Embedding](embedding.md) for capability settings.

## Async work

An `async function` can await an operation. `spawn` starts a task and
`await` obtains its result. Use `amini --async` for desktop async programs.

```mini
async function worker(value)
    await sleep(0.01)
    emit("finished", value)
    return value + 1
end

set task to spawn worker(4)
set message to await receive("finished")
say message
say await task
```

The Python async runtime schedules tasks cooperatively. Android uses JVM
worker threads for spawned tasks, so host callbacks may occur on multiple
threads. Waits and task counts have configurable limits.

## Readable aliases

`print` and `show` mean `say`, `let` means `set`, `define` means `function`,
`otherwise` means `else` and `finish` means `end`. Assignment also accepts
`let name be value`.

Define an alias before using it.

```mini
alias shout to upper
alias display to say
let name be "Ada"
display shout(name)
```

Aliases apply to the rest of the source file. An alias may refer to a function
or a statement word. Existing language words and aliases cannot be redefined.

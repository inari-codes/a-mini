# A Mini

A Mini is an English-oriented programming language with readable, line-oriented
syntax. Version 1.0 includes a self-hosted compiler and a Python-based bytecode VM. Vibe coded for mainly personal uses. Use this with caution.

## Documentation

See [the combined A Mini and Aperture handover](HANDOVER.md) for setup,
verification, remaining work and GitHub publishing instructions.

Start with the [documentation index](docs/README.md) for the tutorial, language
reference, standard library, GUI guide, compiler tools and embedding API.
Android and JVM instructions are in the [Android guide](android/README.md).

## Android and JVM embedding

Run A Mini programs in Android apps with the Kotlin VM and native view adapter.
See the [Android integration guide](android/README.md) for build-time compilation
and app setup.

## Install

Python 3.14 or newer is required. From a source checkout, install with

```bash
python -m pip install -e '.[dev]'
amini --version
amini examples/hello.mini
```

For a built distribution, install the wheel with `python -m pip install path/to/a_mini-1.0.0-py3-none-any.whl`.
The wheel includes examples and the self-hosted compiler under
`share/a-mini` in the Python installation prefix. Tkinter is needed for desktop
GUI programs. The active GUI backend has no third-party Python dependencies.

## Run a program

```bash
amini examples/hello.mini
```

Or use the Python API:

```python
from amini import run, run_file

run('say "Hello"')
run_file("examples/hello.mini")
```

A file run has read/import access to its own directory by default. File writes require a separate host grant. For example:

```bash
amini --allow-write ./examples examples/create_report.mini
```

The CLI accepts `--allow-read DIR`, `--allow-write DIR`, `--allow-network-host HOST`, and `--allow-env NAME` multiple times. Resolved paths, including symlinks, must stay inside a granted directory. Limits can be adjusted with flags such as `--max-steps`, `--max-call-depth`, `--max-output-bytes`, and `--max-source-bytes`. A Mini has no process execution functions.

## Language basics

### Beginner-friendly words

A Mini supports several everyday words. `print` and `show` mean `say`,
`let` means `set`, `define` means `function`, `otherwise` means `else`,
and `finish` means `end`. You can write `let score be 10` or
`set score to 10`.

Define your own words with `alias new_word to existing_word`. An alias for a
function works in expressions and calls. An alias for a statement word works at
the start of a statement. Aliases apply to the rest of that source file in
reading order.

```mini
alias shout to upper
alias display to say
let name be "Ada"
display shout(name)
```

### Variables and expressions

```mini
set score to 10
set total to score * 2 + 1
say total
```

Values include numbers, strings, booleans, lists, and maps. Lists and maps can be read and updated by index or key:

```mini
set names to ["Ada", "Lin"]
set names[1] to "Grace"
set profile to {"name": "A Mini", "version": 1}
say names[1]
say profile["name"]
```

### Conditions and loops

```mini
if score is greater than 10
    say "Passed"
else
    say "Try again"
end

set count to 1
while count is less than or equal to 5
    say count
    set count to count + 1
end
```

### Functions and types

Functions use local parameters and return values. Parameter and return annotations are checked at runtime. Built-in types are `Number`, `Integer`, `Float`, `String`, `Boolean`, `Void`, `List<T>`, and `Map<K, V>`; `Any` accepts any value.

```mini
function first<T>(items: List<T>) -> T
    return items[0]
end

say first(["A Mini", "is readable"])
```

Generic type parameters are inferred from arguments. A type variable used by multiple parameters must resolve to the same type. Type mismatches and unknown type names produce source-located runtime errors. An optional static checker is available with `amini --type-check program.mini`.
It checks known types, function arguments and returns, conditions, and assignments.
Imported functions and dynamically obtained values are treated as `Any`. Runtime
checks still apply. The Python API is `amini.type_checker.check_source(source)`, which
returns a list of source-located diagnostics.

### Modules

Imports use a quoted path and an alias. Paths resolve relative to the importing file, and each resolved path must fit a read capability. Functions are called through the alias:

```mini
import "math.mini" as math
say math.twice(21)
```

The main file's directory is granted for reads and imports by default. `--allow-read` can grant additional directories. Imported source must fit the granted roots and file-size limit. Module imports share source, execution, and import-depth budgets and reject circular imports.

### Structured data

`null` represents an empty value. `json_encode(value)` converts nested Mini lists and
maps to compact JSON, and `json_decode(text)` parses JSON back into Mini values.
JSON maps require string keys. JSON parsing and encoding use the runtime's string,
collection, number, and nesting limits.

```mini
set message to json_decode("{\"ok\":true,\"items\":[1,null]}")
say message["items"][0]
```

### Text and collections

The standard library includes `length`, `lower`, `upper`, `trim`, `split`, `join`,
`replace`, `starts_with`, `ends_with`, `contains`, and `slice(value, start, end)`.
Slice also accepts lists and excludes the end index. Collection helpers include
`append`, `extend`, `remove`, `sort`, `reverse`, `keys`, `values`, `unique`, and
`range`. Map helpers include `get`, `has_key`, and `merge`. Collection operations
that return a list or map create a new bounded value.

```mini
set words to split("red,green,blue", ",")
set words to append(words, "gold")
say join(words, " | ")
say sort([4, 1, 3, 2])
```

### Application utilities and networking

`parse_int`, `parse_float`, and `to_string` convert values. `utc_now()` returns an
ISO 8601 UTC timestamp. `env(name, default)` reads an environment variable only
when the host grants that exact variable name through `Capabilities` or `--allow-env`.

HTTP is disabled by default. `http_get(url)` and `http_post(url, text)` require an
exact hostname grant in `Capabilities(network_hosts=...)` or `--allow-network-host`.
Requests reject redirects and have configurable timeout and response-size limits.
The async runtime supports `await http_get(...)` and `await http_post(...)` without
blocking its event loop.

```bash
amini --allow-network-host api.example.com --allow-env APP_MODE app.mini
```

```python
from amini import Capabilities, run

caps = Capabilities(
    network_hosts=("api.example.com",),
    environment_names=("APP_MODE",),
    max_network_response_bytes=256_000,
    network_timeout_seconds=3,
)
run('say http_get("https://api.example.com/status")', capabilities=caps)
```

### Async functions, tasks, and events

Run async programs with `amini --async program.mini` or `await run_async(source)` in
Python. The regular `run()` API remains synchronous. Async functions can yield with
`await sleep(seconds)`, and `spawn` starts a cooperative task. `emit(name, payload)`
and `await receive(name)` pass JSON-compatible values through bounded event queues.

```mini
async function worker(value)
    await sleep(0.01)
    emit("finished", value)
    return value + 1
end

set task to spawn worker(4)
set message to await receive("finished")
say await task
```

`--max-async-tasks` sets the maximum number of simultaneously running spawned tasks;
`--max-async-wait-seconds` bounds sleep, receive, and await operations. Async tasks
share the normal execution and allocation budgets. They run cooperatively on one
event loop and do not create worker threads.

### Errors

`try` catches runtime errors from its body. `throw` raises an error with a string, number, or boolean message:

```mini
try
    throw "something went wrong"
catch problem
    say problem
end
```

### File resources

Files can be opened only within a host-granted read or write root. Use `with` so the resource closes even when the block raises an error:

```mini
with open("data/message.txt", "r") as message
    say read(message)
end
```

`open(path, mode)` supports `"r"`, `"w"`, and `"a"`. `read(file)` reads text and `write(file, text)` writes text. File handles cannot be read or written after the block closes them. Each file has a byte limit, configurable through `Capabilities(max_file_bytes=...)` or `--max-file-bytes`.

```python
from pathlib import Path
from amini import Capabilities, run_file

caps = Capabilities(
    read_roots=(Path("input").resolve(),),
    write_roots=(Path("output").resolve(),),
    max_file_bytes=2_000_000,
)
run_file("program.mini", capabilities=caps, max_steps=50_000)
```

### GUI applications

The desktop GUI uses Python's Tkinter and themed `ttk` controls. The
[`examples/gui.mini`](examples/gui.mini) toolkit exposes labels, buttons, text
inputs and checkboxes to A Mini programs. Widgets are laid out vertically and
resize with the window. The host selects the `clam` theme when available.
Text entry, keyboard navigation and window controls are handled by Tk.

```mini
import "gui.mini" as gui

set app to gui.create_window("Hello", 360, 180)
set message to gui.label(app, "Welcome")
set button to gui.button(app, "Change message", "change")
set running to true
while running
    set event to gui.next_event(app)
    if event["type"] is equal to "close"
        set running to false
    else
        if event["type"] is equal to "button" and event["name"] is equal to "change"
            gui.set_text(app, message, "Hello from ttk")
        end
    end
end
gui.close(app)
```

Run the examples with

```bash
amini --allow-gui examples/gui_counter.mini
amini --allow-gui examples/gui_demo.mini
```

GUI access requires `Capabilities(allow_gui=True)` or `--allow-gui`. Tkinter
and a graphical desktop are required. Some Linux distributions package Tkinter
separately (for example, `python3-tk`). Run desktop GUI programs on the main
thread. The low-level `gui_render` drawing API remains available through a Tk
canvas. The `gui_widget` and `gui_text` host operations support themed controls.

### Building larger GUI applications

[`examples/gui_apps.mini`](examples/gui_apps.mini) demonstrates a task list with a
menu, tabs, input, a table and a dialog. Run it with
`amini --allow-gui examples/gui_apps.mini`.

Use `gui_widget(window, spec)` to create or update a control. Each spec has a
nonnegative integer `id`, `kind` and `text`. Supported kinds include `label`,
`button`, `input`, `checkbox`, `frame`, `labelframe`, `notebook`, `combobox`,
`spinbox`, `scale`, `progress`, `text`, `listbox`, `tree`, `separator`,
`scrollbar`, `canvas`, and `menu`.

A widget may name a frame or notebook by its `parent` ID. The default layout is
pack. Set `layout` to `grid` and supply `row`, `column`, `sticky` and optional
padding or spans for grid layout. Use `gui_action(window, "grid", options)` to set
row and column weights on a container. Do not mix pack and grid within one
container. Notebook children become tabs. Menus use `items` for command names.
Tables use `columns` and `items` containing rows. A scrollbar names its
`target` widget ID.

`gui_next_event(window)` returns a `widget` event with an `id` and, for controls
such as menus and selectors, a `value`. Checkboxes include `checked`. A close
event has type `close`. Text inputs send an event on Enter, and multiline text
sends one on Ctrl+Enter.

Use `gui_text(window, id)` to read text. The `gui_action(window, action, options)`
operations include `get`, `value`, `items`, `select`, `focus`, `enabled`,
`destroy`, `draw`, `theme`, `title`, `geometry` and `dialog`. Widget operations
take an `id`. Dialog kinds include `info`, `error`, `confirm`, `input`, `open`
and `save`. Canvas drawing accepts the same commands as `gui_render`.

To schedule a timer, call
`gui_action(window, "after", {"id": 1, "milliseconds": 1000})`. The event loop
receives a `timer` event with that ID. Use `gui_action(window, "cancel", {"id": 1})`
to cancel a pending timer.

## Runtime limits

Limits are configurable through `run()`, `run_file()`, `run_async()`, `run_file_async()`, or CLI flags. Defaults are:

- 100,000 statement and loop-condition steps
- 64 nested function calls
- 32 nested module imports
- 128 nested expression evaluations
- 100,000 items in one collection and 250,000 cumulative collection items
- 1 MiB per string and 64 MiB cumulative string values
- 4,096 bits per integer
- 1 MiB per file resource
- 64 MiB cumulative displayed output
- 10 MiB per source file and 32 MiB cumulative source input
- 128 simultaneous spawned async tasks and 30 seconds per async wait

Exceeding a limit raises a source-located `MiniRuntimeError`. Parser nesting, token count (200,000 per source file), and numeric literal size are also bounded. The interpreter does not use Python `eval()` or `exec()` to run A Mini source.

## Current scope

A Mini supports variables, expressions, output, conditions, `while` loops, synchronous and async functions, cooperative tasks and events, text and collection helpers, JSON conversion, capability-gated HTTP and environment access, runtime type annotations with generic function parameters, relative module imports, `try`/`catch`/`throw`, capability-scoped file access, managed file resources, portable bytecode compilation and execution, and configurable limits. Type annotations are checked at runtime, with optional static analysis through `--type-check`. Subprocess execution remains unavailable.

## Compiler and developer tools

`amini --check program.mini` parses without running. `--tokens` prints token locations,
and `--ast` prints the parsed tree as JSON. Compile A Mini source to a portable JSON
`.amb` file and run it with:

```bash
amini --compile program.amb examples/loops.mini
amini --disassemble examples/loops.mini
amini --run-bytecode program.amb
amini --run-bytecode --disassemble program.amb
amini --trace examples/loops.mini
amini --async --run-bytecode program.amb
```

The compiler emits bytecode v2. The VM also reads the earlier v1 format.

The compiler supports literals, variables, lists and maps, indexing, arithmetic,
comparisons, boolean short-circuiting, conditions, loops, typed and generic functions,
imports and module calls, `try`/`catch`/`throw`, managed `with` resources, async
functions, `await`, `spawn`, events, and the standard library. The synchronous VM runs
with `amini --run-bytecode`; async bytecode uses `amini --async --run-bytecode`. Both
VMs validate bytecode and apply the same runtime quotas and builtins as source execution.
The optimizer folds safe constant expressions while preserving branch destinations.

`compile_source`, `compile_program`, bytecode encoding, decoding, and disassembly work
on in-memory data and do not call platform services. Runtime host operations sit behind
the `HostServices` interface. An OS or platform port can pass its own host to `run()`,
`run_async()`, `Runtime`, `AsyncRuntime`, `execute_bytecode()`, or
`execute_bytecode_async()`. The host supplies file resources, module loading, environment
lookups, UTC time, and HTTP requests, and enforces the capabilities it grants. The
default `PythonHostServices` adapter supplies those operations for Python applications
and the desktop CLI.

The self-hosted compiler lives in [`selfhost/compiler.mini`](selfhost/compiler.mini).
It tokenizes and compiles A Mini source to bytecode v2, including functions,
types, collections, imports, exceptions, resources, async expressions and aliases.
It folds constant expressions and preserves short-circuit branch destinations.

Bootstrap and verify the compiler with

```bash
python selfhost/bootstrap.py --output compiler.amb
```

The bootstrap uses the Python compiler for the initial seed, then compares two
successive A Mini-generated compiler generations. To use an existing A Mini
compiler as the seed, pass `--seed compiler.amb`.

Compile another file with the verified compiler and run the result with

```bash
AMINI_SOURCE="@$(pwd)/examples/loops.mini" amini --allow-read . --allow-env AMINI_SOURCE --run-bytecode compiler.amb > loops.amb
amini --run-bytecode loops.amb
```

`AMINI_SOURCE` can also contain source text directly. The bootstrap script uses
larger execution budgets for compiling the compiler itself. The bytecode VM and
desktop host remain implemented in Python.

## Offline packages

`amini package` creates reproducible `.ampkg` ZIP bundles with a manifest and SHA-256 checks
for each selected file. It can list and verify a bundle without extracting it, or install
a verified bundle into a new directory:

```bash
amini package pack --name demo --version 1.2.3 --root . -o demo.ampkg README.md examples/hello.mini
amini package list demo.ampkg
amini package verify demo.ampkg
amini package install demo.ampkg ./vendor/demo
```

The package tool is offline and only includes explicitly selected files inside the
chosen root. It rejects traversal paths, symlinks, oversized files, and hash mismatches.
Installation requires a new destination and writes atomically after verification. A read-only registry can also be hosted as a static JSON index over HTTP.
Create an index locally and add releases with their dependencies.

```bash
aminipkg registry-add --index registry/index.json lib-1.ampkg
aminipkg registry-add --index registry/index.json --dependency 'lib@^1.0.0' app-1.ampkg
aminipkg resolve --index registry/index.json 'app@^1.0.0'
aminipkg sync --index registry/index.json --destination vendor 'app@^1.0.0'
```

The index may be a local file or an HTTP(S) URL. Host the index and its referenced
archives together. The resolver supports exact versions, comparison ranges, `^`,
and `~` for numeric three-part versions. Sync creates a new directory with one
subdirectory per package and an `amini-lock.json` recording selected versions.
The registry is read-only over HTTP. Publishing to a hosted service remains a
separate step.

## License

Licensed under the [MIT License](LICENSE).

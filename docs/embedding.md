# Embedding and host services

## Python API

Use `run` for source text or `run_file` for a file. Pass an output callback to
collect values instead of printing them.

```python
from amini import run, run_file

values = []
run('say 2 + 3', output=values.append)
assert values == [5]
run_file("examples/hello.mini")
```

For async programs, use `await run_async(source)` or
`await run_file_async(path)`. The caller supplies an event loop. The regular
source APIs execute synchronously.

Compile in memory and run bytecode with

```python
from amini import compile_source, execute_bytecode, write_bytecode

document = compile_source('say "Hello"')
write_bytecode("hello.amb", document)
execute_bytecode(document, output=print)
```

`read_bytecode` loads a document from disk, and `disassemble` formats its
instructions. Use `await execute_bytecode_async(document)` for async bytecode.
For imports, provide a base path and read capability when executing bytecode.

## Capabilities

The host decides what external resources a program can access. File runs grant
read access to the source directory by default. Explicit capabilities replace
the defaults, so include any needed read roots.

```python
from pathlib import Path
from amini import Capabilities, run_file

caps = Capabilities(
    read_roots=(Path("examples").resolve(),),
    write_roots=(Path("output").resolve(),),
    environment_names=("APP_MODE",),
    network_hosts=("api.example.com",),
    max_file_bytes=1_048_576,
    network_timeout_seconds=3,
)
run_file("examples/resource_io.mini", capabilities=caps)
```

Network grants match exact hostnames. The desktop host requires
`allow_gui=True` for GUI operations. CLI equivalents include `--allow-read`,
`--allow-write`, `--allow-env`, `--allow-network-host` and `--allow-gui`.
Use only the grants your application needs.

## Limits

The Python runtime bounds statement steps, function and import depth,
expression depth, collection sizes, string sizes, integer size, output and
source input. Async runtimes also bound spawned tasks and waits. Set limits
through the run APIs or the corresponding CLI flags.

```python
from amini import run

run("set count to 0\nwhile count is less than 3\n    set count to count + 1\nend",
    max_steps=100, max_call_depth=16)
```

Use `amini --help` for the complete list of flags. Limit failures raise
source-located runtime errors where available. Catch errors in A Mini with
`try`/`catch` or handle Python exceptions at the embedding boundary.

## Custom hosts

Implement `HostServices` to supply a different platform adapter. The interface
in [host.py](../src/amini/host.py) covers module loading, text resources,
environment, UTC time, HTTP and optional GUI operations. The host is responsible
for enforcing the capabilities it receives. A text resource backend exposes
`open()`, `read(size)`, `write(text)` and `close()` and reports
`existing_size_bytes` for append mode.

The default `PythonHostServices` uses the local filesystem, environment and Tk
GUI. For Android and JVM hosts, see the [Android guide](../android/README.md).

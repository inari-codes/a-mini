# Compiler and developer tools

## Inspect and run

```bash
amini --version
amini --check examples/loops.mini
amini --type-check examples/functions_and_types.mini
amini --tokens examples/loops.mini
amini --ast examples/loops.mini
amini --trace examples/loops.mini
```

`--check` parses the source. `--type-check` runs optional static analysis.
`--tokens` and `--ast` show the lexer and parser output. `--trace` runs the
bytecode with instruction tracing.

## Portable bytecode

Compile source to an `.amb` JSON document and run it with the VM.

```bash
amini --compile loops.amb examples/loops.mini
amini --run-bytecode loops.amb
amini --run-bytecode --disassemble loops.amb
amini --compile loops-unoptimized.amb --no-optimize examples/loops.mini
```

The compiler emits version 2 bytecode. The Python VM also reads version 1.
Constant folding is enabled by default. Use `--no-optimize` when comparing
instruction sequences. Async programs can be run with

```bash
amini --async examples/async_events.mini
amini --compile events.amb examples/async_events.mini
amini --async --run-bytecode events.amb
```

Module imports still need their referenced files on the desktop. Android builds
compile each source file to an asset and resolve imports there.

## Self-hosted compiler

The compiler in [selfhost/compiler.mini](../selfhost/compiler.mini) is written
in A Mini. Bootstrap it with the Python compiler and compare successive
A Mini-generated compiler generations.

```bash
python selfhost/bootstrap.py --output compiler.amb
```

Pass `--seed existing-compiler.amb` to start from an existing compiler.
The bootstrap script uses increased execution budgets. The compiler accepts
source text in `AMINI_SOURCE` or an `@` followed by a source path.

```bash
AMINI_SOURCE="@$(pwd)/examples/loops.mini" amini --allow-read . --allow-env AMINI_SOURCE --run-bytecode compiler.amb > loops.amb
amini --run-bytecode loops.amb
```

These commands use a POSIX shell. In PowerShell, set `$env:AMINI_SOURCE`
before invoking `amini` and redirect output using a UTF-8-compatible method.

## Packages

Create and inspect a reproducible archive with explicitly selected files.

```bash
aminipkg pack --name demo --version 1.0.0 --root . -o demo.ampkg examples/hello.mini
aminipkg list demo.ampkg
aminipkg verify demo.ampkg
aminipkg install demo.ampkg vendor/demo
```

The destination must be new. Package manifests record file hashes. The package
tool rejects symlinks and paths outside the selected root.

A registry index can describe releases and dependencies. Add each archive to
a local index, then resolve or install requirements.

```bash
aminipkg registry-add --index registry/index.json demo.ampkg
aminipkg resolve --index registry/index.json 'demo@^1.0.0'
aminipkg sync --index registry/index.json --destination vendor-resolved 'demo@^1.0.0'
```

Use `--dependency 'name@^1.0.0'` with `registry-add` to record a dependency.
The resolver supports exact versions, comparison operators, `^` and `~`.
Indexes can be local files or HTTP(S) URLs. Relative archive locations resolve
from the index location. Sync writes an `amini-lock.json` file in the new
destination.

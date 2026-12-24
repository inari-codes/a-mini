# `amini-rs` — Rust VM & Cranelift JIT for A Mini

This directory contains the `amini-vm` crate and the `amini-rs` binary: a
fast bytecode VM and Cranelift JIT compiler for A Mini (`.amb`) bytecode,
used as an optional backend to the Python VM.

## Prerequisites

- Rust toolchain: `~/.cargo/bin/cargo` and `~/.cargo/bin/rustc` (not on the
  default PATH; add `~/.cargo/bin` to `PATH` if desired).
- The crate's dependencies are vendored/cached, so builds work offline.

## Build

```bash
~/.cargo/bin/cargo build --release --offline --manifest-path rust/Cargo.toml
```

This produces:

```
rust/target/release/amini-rs
```

## Run

The binary takes a compiled `.amb` bytecode file (produced by
`amini --compile` / `amini run_bytecode` from Python):

```bash
# Run with the Cranelift JIT (default)
rust/target/release/amini-rs run path/to/file.amb

# Run without the JIT (pure interpreter)
rust/target/release/amini-rs run --no-jit path/to/file.amb

# Raise the step limit for long-running programs
rust/target/release/amini-rs run --max-steps 10000000 path/to/file.amb
```

Usage:

```
amini-rs run [--no-jit] [--max-steps N] <file.amb>
amini-rs parity [--no-jit] <fixtures.json>
amini-rs bench [--no-jit] [--iters N] <file.amb>
```

## Python / CLI integration

The Python `amini` CLI can delegate to this binary with the `--jit` (alias
`--rust`) flag; `--no-jit` disables the Cranelift JIT:

```bash
# Run via Rust VM (JIT)
PYTHONPATH=src .venv/bin/python -m amini.cli --jit path/to/file.mini

# Run via Rust VM (interpreter only)
PYTHONPATH=src .venv/bin/python -m amini.cli --jit --no-jit path/to/file.mini

# Compile to .amb then run that bytecode through the Rust VM
PYTHONPATH=src .venv/bin/python -m amini.cli --compile /tmp/prog.amb path/to/file.mini
PYTHONPATH=src .venv/bin/python -m amini.cli --jit --run-bytecode /tmp/prog.amb
```

Default Python execution is unchanged; the Rust backend is opt-in. If
`rust/target/release/amini-rs` is missing, `--jit` reports a clear error.

The binary location can be overridden with the `AMINI_RUST_BINARY` environment
variable.

## Parity checks

Generate fixtures with the reference Python VM, then run them through `amini-rs`:

```bash
PYTHONPATH=src .venv/bin/python android/tests/generate_fixtures.py /tmp/amini-fixtures.json
rust/target/release/amini-rs parity /tmp/amini-fixtures.json
```

Expected: `20 passed, 0 skipped, 0 failed`.

## Benchmarks

```bash
rust/target/release/amini-rs bench path/to/file.amb
rust/target/release/amini-rs bench --iters 100 path/to/file.amb
```

Python benchmarks live in `benchmarks/`:

```bash
PYTHONPATH=src .venv/bin/python benchmarks/run_benchmarks.py
```

## Supported features

- Hot `i64` and `f64` `while` loops compiled to native code via Cranelift,
  with signed-overflow / division-by-zero bailout back to the interpreter.
- Hot `i64` functions, including direct self-recursion (e.g. `fib(n)`).
- Cooperative async (`async function`, `spawn`, `await`, `sleep`, `emit`,
  `receive`) — see `rust/src/async_rt.rs`.
- All standard bytecode built-ins (`append`, `pop`, `length`, `join`,
  `split`, `upper`, `lower`, `trim`, `replace`, `slice`, `sort`,
  `parse_int`, `parse_float`, `json_encode`, `json_decode`, `utc_now`,
  `str`, `abs`, …).

## Notes

- The Rust VM uses `i64` integers, so signed overflow wraps (and bails the JIT
  to the interpreter) rather than growing to arbitrary precision like Python.
- `rust/` is built independently of the Python package and is not required for
  normal `amini` operation.

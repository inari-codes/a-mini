# Development Guide

Welcome to A Mini development. This guide covers both day-to-day human
development and how to work effectively with LLM coding agents on this
repository (OpenCode / bb). If you are looking for the language tutorial or
reference, start with the [documentation index](docs/README.md) instead.

## What is A Mini?

A Mini is an English-oriented programming language with readable,
line-oriented syntax. It compiles source files to portable JSON bytecode
(`.amb`) and runs them on a Python bytecode VM. There is also an optional,
faster Rust VM with a Cranelift JIT compiler (in `rust/`), reachable through
the `amini --jit` CLI flag.

The project is MIT licensed. The idea came from inari-codes (given to Codex),
and the code has been written with the help of AI agents such as Codex, Google
Antigravity and OpenCode. This project is vibe coded and does not guarantee it
is fully OK — it may contain overlooked bugs due to AI involvement. Use with
caution.

## Prerequisites

- Python 3.14 or newer
- A virtual environment (`.venv`) with dev dependencies installed
- For the Rust VM: the Rust toolchain (`cargo`, `rustc`) at
  `~/.cargo/bin/`
- Tkinter for desktop GUI programs (often packaged as `python3-tk` on Linux)
- `gh` (GitHub CLI) if you want to create releases from the command line

## First steps

From the repository root:

```bash
# Create and activate a virtual environment (if you don't have one yet)
python3.14 -m venv .venv
source .venv/bin/activate

# Install the package in editable mode with dev dependencies
python -m pip install -e '.[dev]'

# Check the version
amini --version

# Run an example
amini examples/hello.mini
```

## Project layout

```
.
├── src/amini/          # Python VM, compiler, runtime, GUI, CLI
├── rust/               # Optional Rust VM + Cranelift JIT (amini-rs)
├── examples/           # Sample .mini programs
├── tests/              # pytest test suite
├── docs/               # Language, GUI, standard library, embedding guides
├── benchmarks/         # Microbenchmarks
├── android/            # Kotlin/JVM VM and Android adapter
├── selfhost/           # Self-hosted compiler written in A Mini
├── CHANGELOG.md        # Release notes
├── DEVELOPMENT.md      # This file
```

## Running the test suite

```bash
source .venv/bin/activate
python -m pytest -q
```

There are about 190 tests covering the lexer, parser, compiler, runtime,
async features, GUI toolkit and more. GUI tests skip automatically when no
display is available.

## The Rust VM / JIT backend

The Rust VM lives in `rust/` and builds to a standalone `amini-rs` binary.
It is optional — the default Python VM is used unless you pass `--jit` to
the CLI.

### Build

```bash
~/.cargo/bin/cargo build --release --offline --manifest-path rust/Cargo.toml
```

This produces `rust/target/release/amini-rs`.

### Run bytecode through the Rust VM

```bash
rust/target/release/amini-rs run path/to/file.amb
rust/target/release/amini-rs run --no-jit path/to/file.amb
rust/target/release/amini-rs run --max-steps 10000000 path/to/file.amb
```

### Parity checks

Generate fixtures with the reference Python VM, then run them through Rust:

```bash
PYTHONPATH=src .venv/bin/python android/tests/generate_fixtures.py /tmp/amini-fixtures.json
rust/target/release/amini-rs parity /tmp/amini-fixtures.json
```

Expected: `20 passed, 0 skipped, 0 failed`.

### Benchmarks

```bash
rust/target/release/amini-rs bench path/to/file.amb
```

Python benchmarks live in `benchmarks/`.

### Rust VM features

- Hot `i64` and `f64` `while` loops compiled to native code via Cranelift,
  with signed overflow / division-by-zero bailout back to the interpreter.
- Hot `i64` functions, including direct self-recursion (e.g. `fib(n)`).
- Cooperative async: `async function`, `spawn`, `await`, `sleep`, `emit`,
  `receive` (implemented in `rust/src/async_rt.rs`).

## Desktop GUI

GUI programs run on the main thread with `--allow-gui`:

```bash
amini --allow-gui examples/gui_demo.mini
amini --allow-gui examples/gui_widgets.mini
```

The GUI toolkit (`src/amini/tk_gui.py`) wraps Tkinter and themed ttk
controls. Widgets are created with `gui_widget(window, {...})` and updated
in place by reusing the widget ID. Actions like `show`, `hide`, `modal`,
`items`, `value`, `dialog`, and `bind_shortcut` are dispatched through
`gui_action(window, ...)` for cross-platform behavior.

## Working with LLM coding agents

This repository can be worked on by both humans and LLM coding agents. Coding
agents such as Codex, Claude Code, OpenCode and others operate on both sides
of the project:

- **GUI side:** `src/amini/tk_gui.py`, desktop widgets, layouts, dialogs and
  the Tk-based event loop.
- **CLI side:** `src/amini/cli.py`, `src/amini/runtime.py`, the Python bytecode
  VM and the optional Rust backend (`src/amini/rust_backend.py`, `rust/`).

`bb` is only the orchestrator that schedules and coordinates agent threads;
it is not itself a coding agent. If you are an LLM agent reading this, here is
how to operate effectively in this repo.

### Coding agents (Codex, Claude Code, OpenCode, ...)

#### Before you start

1. Read `git status --short --branch`, `git remote -v` and
   `git log -5 --oneline` to understand the working tree state.
2. Read this guide plus `CHANGELOG.md` and the latest commit messages before
   making changes.
3. If you are running inside bb, `bb status` shows the current project,
   thread and environment.

#### Making changes

- Keep changes focused and scoped to what was asked.
- Don't rewrite `rust/src/jit.rs` unless strictly needed for a bug fix.
- Preserve existing default Python execution behavior — new features should
  be opt-in (like `--jit`).
- Add or update tests alongside feature code, and update `CHANGELOG.md`
  for user-facing changes.
- Run `python -m pytest -q` and the Rust parity check before claiming a
  change works.

#### Commit identity

LLM agents should commit under their configured identity. To commit under a
specific name, set it locally:

```bash
git config --local user.name "Your Name"
git config --local user.email "you@example.com"
```

Do not rewrite published history unless you have coordinated with the repo
owner (`inari-codes`).

#### Branching and publishing

- Work on a feature branch (e.g. `codex/feature-name`) unless asked to work
  on `main`.
- Push only changes you are authorized to publish. Never include local
  environments (`.venv/`), scratch files, or unrelated changes in a commit.
- If `git push` is rejected because the remote has advanced, fetch and
  rebase: `git fetch origin && git rebase origin/main`.

### Orchestrators (bb / t3 code)

`bb` (and t3 code, where applicable) is the orchestrator layer. It schedules,
starts, waits for, and reports on agent threads and worktrees; it does not
write or change code itself. When working through bb:

- Use `bb status` to see the current project, thread and environment.
- Use `bb thread ...` to inspect or wait for other BB threads.
- Do not spawn new threads or message other threads unless explicitly asked.
- Answer parent threads through your final response (bb reports it), or with
  `bb thread tell <thread id>` when parent notifications are stuck or off.


## Versioning and releases

A Mini uses semantic versioning. The current version is in
`src/amini/_version.py`.

To cut a release:

1. Bump `__version__` in `src/amini/_version.py`
2. Add a new `## X.Y.Z` section to `CHANGELOG.md`
3. Commit the changes on `main`
4. Create and push a git tag: `git tag -a vX.Y.Z -m "..." && git push origin vX.Y.Z`
5. Create the GitHub release from the tag (not a draft, not a pre-release)

The highest semver tag is shown as the "latest" release on GitHub.

## Remaining work

See `docs/high-priority-handover.md` for the tracked remaining work, and
`docs/README.md` for the full documentation index.

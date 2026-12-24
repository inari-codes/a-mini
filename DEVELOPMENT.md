# Development Guide

Welcome to A Mini development. This guide covers both day-to-day human
development and how to work effectively with LLM coding agents on this
repository. If you are looking for the language tutorial or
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
is fully OK - it may contain overlooked bugs due to AI involvement. Use with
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

### Orchestrators (bb / T3 Code)

`bb` and T3 Code are orchestrator layers. They schedule, start, wait for, and
report on agent threads and worktrees, they do not write or change code
themselves. Coding happens in the coding agents (Codex, Claude Code, OpenCode
and others), while the orchestrator coordinates them. Orchestrators are great for developers using many AI coding agents at the same time without having to use separate GUI/CLI clients.

#### bb (getbb.app)

bb is an IDE that runs all your coding agents in one workspace. It is
customizable with prompts and community plugins, runs on macOS, Windows and
Linux, and has mobile apps for iPhone and Android.

Key capabilities:
- **Parallel agents:** ask one agent to plan, another to build, another to
  review — and follow the handoffs in one thread.
- **Persistent agents:** agents keep working on your machine; you get notified
  on your phone when a decision needs you.
- **Plugins:** 500+ community plugins are available through the bb marketplace.
- **Guides:** orchestrate agents, schedule agents, test web apps, automate
  browser tasks, run dev servers, work from anywhere.

Common `bb` CLI commands:
- `bb status` — see the current project, thread and environment.
- `bb thread ...` — inspect or wait for other BB threads.
- `bb thread tell <thread id>` — answer a parent thread when parent
  notifications are stuck or off.
- `bb guide` / `bb guide <chapter>` — BB concepts and command details.

When working through bb:
- Do not spawn new threads or message other threads unless explicitly asked.
- Answer parent threads through your final response (bb reports it), or with
  `bb thread tell <thread id>` when parent notifications are stuck or off.
- Never send acknowledgements or thanks, and do not wait for a reply to a
  message that asks for nothing.

#### T3 Code (t3.codes)

T3 Code is an agent manager for your computers, your agents and your
subscriptions. It works with every coding agent (Claude Code, Codex CLI,
OpenCode, Grok Build, Muse Code, Antigravity and more) and lets you use all
your agents across all your computers from one inbox. The desktop app is also
reachable by running `t3` in a terminal.

Typical workflow, based on the [T3 Code getting started
guide](https://t3code.org/guides/getting-started):

1. **Open T3 Code and find your agents.** Open the desktop app or run `t3` in
   a terminal. A new install starts on the Welcome page, which lists the
   agents T3 Code found on this computer. Click **Add more agents** to see
   every supported agent.

2. **Sign in to the agent.** Click **Sign in** next to the agent. T3 Code opens
   a terminal with the login command already typed (for example
   `claude auth login` or `codex login`). Press Enter and finish logging in in
   the browser window it opens. You can also run the login command yourself in
   any terminal on the same machine. Done when the agent no longer says "Not
   authenticated".

3. **Check the agent in Settings → Providers.** Click the gear icon at the
   bottom-left of the sidebar, then **Providers**. If an agent says **Not
   found** but works in your terminal, paste its full path (from `which
   claude` or `which codex`) into **Binary path**. Make sure the agent’s toggle
   is on. Done when the agent’s card says **Authenticated**.

4. **Add your project.** On the home screen, click **Add project** and choose
   **Local folder**. Type the folder path (or drag a folder onto the sidebar,
   or run `t3 app` inside the repo). Done when the screen asks "What should we
   build in *your-project*?"

5. **Know the new-thread screen.** Everything for a new task is on one screen:
   where the agent works, which agent and model run the task, and what the
   agent may do without asking.

6. **Choose "New worktree" when the agent will change code.** Click **Current
   checkout** under the message box and choose **New worktree**. Use **Current
   checkout** only when the task only reads code or you want edits in your
   working copy. **New worktree** gives the agent its own branch and folder,
   which is safer when several agents run at once.

7. **Switch to Supervised mode.** New threads start in **Full access** (no
   approval prompts). For your first runs, click the mode label and pick the
   lock icon (**Supervised**), which asks before commands and file changes.
   Shortcut: `mod+shift+a` (`Cmd` on macOS, `Ctrl` on Windows/Linux). Make it
   the default in Settings → Threads → New threads.

8. **Send a read-only task first.** Type something like:

   ```
   Read this repository and explain what it does, how it's structured,
   and how to run the tests. Don't change any files.
   ```

   Done when you get an answer and no files changed.

9. **Ask for a change and approve it.** Start another thread (**New worktree**,
   **Supervised**) and ask for a small change. In Supervised mode the agent
   stops before editing a file and before running a command; click **Approve**
   or **Decline** (with a reason) in the sidebar.

10. **Review the diff, commit, open a PR.** When the agent finishes, click
    **Open diff** to review the changes, then **Commit**. T3 Code writes the
    commit message and commits to the thread’s branch. After the commit, use
    the Git actions to push and open a pull request. T3 Code needs GitHub CLI
    (`gh auth login`), `GH_TOKEN`, or a token in Settings → Source control to
    create pull requests on GitHub.

Common problems:
- Message box says "Enable a provider in Settings to send a message": no agent
  is ready. Do Steps 2–3.
- Agent shows **Not found**: set **Binary path** in Settings → Providers.
- Agent shows **Not authenticated**: run its login command on the machine
  running T3 Code.
- Worktrees filling your disk: Settings → Worktrees → turn on automatic
  cleanup.
- Agents stop when the laptop sleeps: the server runs on that machine; keep it
  awake, or run T3 Code on an always-on machine.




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

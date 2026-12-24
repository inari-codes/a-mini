# Changelog

## 1.1.0

### Rust VM and Cranelift JIT (`rust/`)

- Fast Rust bytecode VM (`amini-vm`) and Cranelift JIT compiler as an optional
  backend to the Python VM. Build with `cargo build --release --offline
  --manifest-path rust/Cargo.toml`.
- Hot `i64` and `f64` `while` loops compiled to native code, with signed
  overflow / division-by-zero bailout back to the interpreter.
- Hot `i64` functions, including direct self-recursion (e.g. `fib(n)`).
- Cooperative async runtime: `async function`, `spawn`, `await`, `sleep`,
  `emit`, `receive` — implemented in `rust/src/async_rt.rs`.
- Parity checks pass: `20 passed, 0 skipped, 0 failed` against the shared
  fixture set.
- `rust/README.md` documents build, run, parity and benchmark steps.
- `tests/test_rust_jit.py` verifies Python vs Rust/JIT parity (auto-skips when
  `rust/target/release/amini-rs` is not built).

### CLI integration (part #5)

- `amini --jit` (alias `--rust`) runs source or compiled `.amb` bytecode
  through `amini-rs`; `--no-jit` disables the Cranelift JIT.
- `amini --run-bytecode --jit` executes `.amb` files through the Rust VM.
- A missing binary reports a clear error (`AMINI_RUST_BINARY` override
  supported). Default Python execution is unchanged.

### Async runtime (part #4)

- All 20 `amini-rs parity` fixtures pass, including both `async_events`
  cases (`sleep`, `emit`, `receive`, `spawn`, `await`).

### Desktop GUI

- Unified mousewheel scrolling across Linux (`<Button-4>`/`<Button-5>`),
  Windows (`<MouseWheel>`, delta / 120) and macOS (`<MouseWheel>`, raw delta)
  on `text`, `listbox`, `canvas` and `tree`.
- Classic `tk_*` widgets are painted with the active ttk theme colors when no
  explicit `bg`/`fg` is set, reducing theme mismatch in light/dark mode.
- In-place updates: `optionmenu`, `menubutton` and `menu` replace their item
  lists on reconfigure; `scale`, `tk_scale`, `progress` and `labeledscale`
  refresh `min`/`max`.
- `listbox` and `tree` emit double-click/activate events.
- `toplevel` windows gain `show`, `hide` and `modal` (`grab_set`) actions.
- The main window gains a `close` action that destroys the root so the process
  exits after a `"close"` event.
- Updated `docs/desktop-gui.md`; added `examples/gui_widgets.mini`
  demonstrating radio, panedwindow, optionmenu, menubutton, menu, toplevel,
  platform, bind_shortcut and dialogs.

## 1.0.0

The first stable A Mini release establishes the language, bytecode compiler,
Python runtime and desktop tooling.

### Language and tooling

- Readable statements, beginner-friendly synonyms and user-defined aliases.
- Functions with runtime type annotations and generic parameters, plus optional
  static analysis through `amini --type-check`.
- Lists, maps, JSON, modules, exceptions, managed file resources and a standard
  library for text and collections.
- Cooperative async functions, tasks and events.
- Portable bytecode v2, a VM, disassembly, tracing and constant folding.
- An A Mini compiler that compiles itself. The bootstrap verifies identical
  output across successive compiler generations.
- Tkinter and ttk desktop controls, layouts, menus, dialogs, canvas drawing
  and timers.
- Package archives, dependency resolution and read-only HTTP registry indexes.

### Distribution

- Python 3.14 or newer is required.
- Wheels include examples and the self-hosted compiler under `share/a-mini`.
- Tkinter is required for desktop applications.
- Both `amini` and `aminipkg` support `--version`.

### Scope

The VM and desktop host are implemented in Python. Static analysis treats
imported functions and dynamically obtained values as `Any`. Registry indexes
can be hosted as static files. Hosted publishing and automatic package imports
remain outside the release scope.

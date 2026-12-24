# A Mini and Aperture handover

This guide is for a new AI or developer taking over both projects. Read the
repository files and check the current Git state before editing. The snapshot
below reflects the GitHub revisions inspected for this handover.

## Projects and ownership

| Project | Repository | Snapshot |
| --- | --- | --- |
| A Mini | [inari-codes/a-mini](https://github.com/inari-codes/a-mini) | `396b1b9`, `main` |
| Aperture Application Runtime | [inari-codes/aperture-runtime](https://github.com/inari-codes/aperture-runtime) | `60e08c8`, `main` |

Both repositories use the MIT license. A Mini is an English-oriented
programming language, compiler and runtime. Aperture is an Android application
platform that hosts A Mini programs. Aperture has its own adapted VM and
bundled compiler seed. Changes in A Mini do not automatically reach Aperture.

A Mini's latest compiler source differs from Aperture's bundled compiler source.
Aperture's Kotlin files identify their upstream adaptation as A Mini
`7de83be`. Treat the current seed and VM as a pair until a newer pair has been
verified on the JVM and Android.

## First steps

1. Locate both checkouts and read their README, roadmap and this guide.
2. In each checkout run `git status --short --branch`, `git remote -v` and
   `git log -5 --oneline`. Preserve existing changes. Ask about changes whose
   ownership or purpose is unclear.
3. Fetch the remote and compare the branch with its upstream before publishing.
4. Run the relevant baseline checks below. Record any unavailable tools or
   device tests. Work on a branch for larger changes and keep changes focused.

A fresh checkout can be made with GitHub CLI

```bash
gh repo clone inari-codes/a-mini
gh repo clone inari-codes/aperture-runtime
```

Or use ordinary Git

```bash
git clone https://github.com/inari-codes/a-mini.git
git clone https://github.com/inari-codes/aperture-runtime.git
```

These commands create new directories. Use existing checkouts when available.
CodeAssist may hold Aperture on an Android device. The GitHub clone is a
snapshot of published files and cannot show unpublished CodeAssist changes.
Check the live project and its project memory if the connector is available.

## A Mini architecture

- `src/amini/lexer.py` and `tokens.py` tokenize source. `parser.py` builds
  the nodes in `ast_nodes.py`. Read these together when changing syntax.
- `runtime.py` executes the AST and implements built-ins. `async_runtime.py`
  handles cooperative async execution. `__init__.py` exposes the Python API.
- `bytecode.py` compiles source and runs the portable JSON-based `.amb` VM,
  including an async VM. The current compiler emits bytecode version 2.
- `selfhost/compiler.mini` is the compiler written in A Mini.
  `selfhost/bootstrap.py` builds a seed with Python, compiles the compiler
  twice and checks that the resulting generations match.
- `host.py` defines host services. `python_host.py` implements desktop services
  and `tk_gui.py` supplies the Tkinter/ttk GUI. Desktop resource access is
  controlled by the host's capabilities.
- `type_checker.py` provides optional static analysis. Imported function
  signatures and simple return and collection types can be inferred when
  source locations are available. Unknown values remain `Any`.
- `module_paths.py` resolves desktop `pkg:` imports under `vendor`.
  `packages.py`, `registry.py` and `package_cli.py` implement `.ampkg`
  archives and the `aminipkg` tools.
- `android/amini` contains the Kotlin/JVM VM under `dev.aminilanguage.vm`
  and the native Android adapter under `dev.aminilanguage.android`.
  `android/scripts` builds libraries and compiles source assets.
  `android/tests` contains Python fixtures and the Kotlin parity runner.
- `editor/vscode` contains the VS Code grammar, completion provider and
  development-host launch configuration.
- `docs` contains the language, standard library, GUI, embedding and tools
  guides. `examples` and `tests` contain programs and pytest coverage.
- `benchmarks` contains microbenchmarks for string indexing, concatenation
  and loops.
- `src/amini/aot.py` is an ahead-of-time compiler that turns `.amb` bytecode
  into specialized Python source. It is not a JIT and does not yet match the
  generic VM in all cases (builtins and control flow are partially covered).

### A Mini development

Python 3.14 or newer is required. From the repository root on Linux or macOS

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q
amini --version
amini examples/hello.mini
amini --type-check examples/functions_and_types.mini
python selfhost/bootstrap.py --output /tmp/amini-compiler.amb
```

On Windows, create the environment with `py -3.14 -m venv .venv` and use
`.venv\Scripts\python.exe` in place of `python`. The executables are in
`.venv\Scripts`. Tkinter must be available for desktop GUI examples.

The bootstrap takes longer than the unit tests. At the snapshot above,
179 tests passed and the stage 2 and stage 3 compiler outputs matched.
The bootstrap verifies the Python VM path. It does not prove Android parity.

Useful commands

```bash
amini --check examples/loops.mini
amini --format examples/loops.mini
amini --compile /tmp/loops.amb examples/loops.mini
amini --run-bytecode /tmp/loops.amb
amini --run-bytecode --disassemble /tmp/loops.amb
amini --async examples/async_events.mini
aminipkg --help
PYTHONPATH=src python benchmarks/run_benchmarks.py
```

Use `--format --write` only when you intend to modify the input file.
Use `amini --help` for the available runtime options.

A Mini uses `set name to value`, `function name(args)`, `if`, `while`,
`for each item in collection` and `end`. Lists, maps, imports, exceptions,
types, aliases, async functions and GUI built-ins are available. A sample
module is imported with `import "math.mini" as math`. Desktop package
imports use `import "pkg:math" as math` and resolve to
`vendor/math/main.mini`. Android package resolution is still pending.

For example, a source module can export a function

```mini
function twice(value: Number) -> Number
    return value * 2
end
```

An entry file can import it and use a loop

```mini
import "math.mini" as math
for each n in [1, 2, 3]
    say math.twice(n)
end
```

When adding syntax, update the parser, runtime or lowering, type checker,
bytecode compiler and self-hosted compiler as needed. Add tests that compare
tree execution, bytecode execution and self-hosted output. Check the Kotlin
VM separately before claiming cross-platform support.

### A Mini Android library

For JVM parity checks, install a JDK and Kotlin compiler and run from the
repository root. See [android/README.md](android/README.md) for details.

```bash
PYTHONPATH=src python android/tests/generate_fixtures.py /tmp/amini-fixtures.json
kotlinc android/amini/src/main/kotlin/dev/aminilanguage/vm/*.kt \
  android/tests/ParityMain.kt -include-runtime -d /tmp/amini-parity.jar
java -jar /tmp/amini-parity.jar /tmp/amini-fixtures.json
```

For the Android AAR, set `KOTLINC` to the Kotlin compiler executable and
`ANDROID_JAR` to an installed SDK platform's `android.jar`, then run
`bash android/scripts/build.sh`. The script writes the AAR and JVM JAR
under `android/dist`. Follow the Android guide for app integration and
build-time compilation of `.mini` assets. The device runs Kotlin bytecode
interpretation and does not bundle Python.

### A Mini remaining work

The separate high-priority list is in [docs/high-priority-handover.md](docs/high-priority-handover.md).

- Check Python/Kotlin behavior with shared fixtures, including Unicode,
  errors, new loops and package imports. Android `pkg:` resolution needs an
  asset mapping or another documented strategy.
- Measure string indexing and iteration before optimizing. Preserve indexing
  semantics and add benchmarks and regression cases. Benchmarks now exist in
  `benchmarks/`; run them with `python benchmarks/run_benchmarks.py`.
- Add automated Python, bootstrap and Kotlin checks in CI. CI now exists in
  `.github/workflows/ci.yml`; it runs pytest, the self-host bootstrap and
  Kotlin parity on every push/PR.
- Keep the self-hosted compiler in sync with syntax changes. Test the tree
  runtime, compiled VM and self-hosted compiler for each new construct.
- **JIT (not started):** The Python VM is a tree-walking interpreter plus a
  bytecode interpreter with no JIT or AOT to machine code. The AOT compiler
  in `src/amini/aot.py` compiles `.amb` to specialized Python source but is
  not yet faster than the generic VM for arithmetic and string concatenation.
  A real JIT would require a code-generation backend (e.g. a Python-bytecode
  emitter, or LLVM/CRuby-style tracing) and is a significant undertaking.
- String concatenation in loops still allocates a new string on every
  iteration. The Kotlin VM's `slice` and `length` now avoid full-string
  list allocation, and `replace` supports an optional count argument, but
  repeated `s = s + "x"` patterns remain O(n²) in total characters.

## Aperture architecture

Aperture's root namespace is `dev.aperture`. Keep it stable.

- `engine` is a Java 8 lifecycle facade. `Host` and `LanguageBackend` define
  the boundary, and `ApertureRuntime` handles backend errors.
- `app/src/main/java/dev/aperture/MainActivity.java` owns the library,
  editor, document picker, run screen, worker and back navigation.
- `app/src/main/java/dev/aperture/storage/AppStore.java` manages installed
  apps, source files, drafts and per-app data. It now also supports app
  export/import (`aperture-app-bundle` JSON) and per-app icons.
- `app/src/main/kotlin/dev/aperture/core` contains the compiler adapter and
  JSON/value support. `AMiniCompiler` runs the bundled self-hosted compiler.
- `runtime/AMiniBackend.kt` compiles each app's source and runs it through
  `runtime/MiniVm.kt`. `modules/AppModules.kt` loads and compiles installed
  source modules. `std/MiniBuiltins.kt` implements the built-ins.
- `api/Host.kt` defines host services and limits. `ui/AndroidMiniHost.kt`
  maps A Mini GUI operations to native Android views. `ui/AndroidHost.java`
  reports host messages.
- `app/src/main/assets/runtime/compiler.mini` and `compiler.amb` are the
  compiler source and matching seed. `assets/apps/counter.mini` is the
  bundled sample.
- `.platform/workspace.json` and the module `module.toml` files describe
  the CodeAssist workspace. The app is named **Aperture Host**.
- `TODO.md` tracks the Android roadmap. `tools/AMiniChecks.kt` and
  `tools/StorageChecks.kt` provide optional smoke checks.
- `scripts/regenerate_seed.py` regenerates the Aperture compiler seed from
  A Mini's `selfhost/compiler.mini`.

### Aperture behavior and limitations

The library seeds a Counter sample. Users can create, install, edit, run and
delete apps. The Android document picker copies selected `.mini` files into
private storage. Multi-file installs need `main.mini` and flat module names
such as `math.mini`. Each app has `src`, `data` and optional `drafts` folders.
The editor saves drafts while typing and offers Save, Discard and Cancel on
leaving a changed file. App data persists across runs and is removed when
the app is deleted. Apps can now be exported to a portable JSON bundle and
re-imported. Each app can have an optional `icon.png` in its directory; a
default icon (colored circle with the app initial) is shown when none is
provided.

Compilation happens on the device on a worker thread. Native UI work is
dispatched to the main thread. Running apps stop on activity recreation.
A custom per-app permission manager is not implemented. Device UI behavior
was still unverified in the repository README. Check real hardware or an
emulator before claiming device verification.

The VM is adapted from A Mini and uses `dev.aperture` packages. Do not copy
Kotlin files verbatim from `dev.aminilanguage`. Review API and host differences
and test each port. A Mini's desktop package importer is not currently
mapped to Aperture's flat installed modules.

### Aperture development and verification

Open the checkout in CodeAssist. The app module declares compile/target SDK
37 and minimum SDK 21 in `app/module.toml`. Check the installed SDK and
CodeAssist's current build configuration before changing these values.
The repository does not provide a Gradle wrapper.

1. Run the `engine` module's `dev.aperture.tools.ConsoleHost` through
   CodeAssist's `run_program` action. Expected output is
   `Aperture runtime lifecycle OK`.
2. Build `assemble:app:debug` in CodeAssist. A successful build alone
   does not verify native views.
3. If a compatible JVM compilation environment is available, run
   `AMiniChecks.verify(seed, counterSource)` with the bundled assets.
   Its checks exercise compilation, arithmetic and simulated counter events.
4. On an Android worker thread, `StorageChecks.verify(context)` exercises
   temporary app installation, module loading and drafts.
5. On a device or emulator, check the library, document selection,
   multi-file imports, editor save/revert/draft recovery, Run, GUI events,
   Back, deletion and rotation. Record device and Android version.

No live CodeAssist session or device was available for this handover.
The published repository and its documentation were inspected.

For a headless Java lifecycle check on a machine with a JDK, the engine can
also be compiled from the repository root

```bash
mkdir -p /tmp/aperture-engine-classes
javac -d /tmp/aperture-engine-classes $(find engine/src/main/java -name '*.java')
java -cp /tmp/aperture-engine-classes dev.aperture.tools.ConsoleHost
```

For the Kotlin compiler and simulated counter check, a compatible Kotlin
compiler and JDK can compile the JVM-only subset from the repository root

```bash
KOTLIN_ROOT=app/src/main/kotlin/dev/aperture
kotlinc "$KOTLIN_ROOT"/api/Host.kt "$KOTLIN_ROOT"/core/*.kt \
  "$KOTLIN_ROOT"/runtime/MiniVm.kt "$KOTLIN_ROOT"/std/*.kt \
  "$KOTLIN_ROOT"/tools/AMiniChecks.kt -include-runtime -d /tmp/aperture-checks.jar
java -cp /tmp/aperture-checks.jar dev.aperture.tools.AMiniChecks \
  app/src/main/assets/runtime/compiler.amb app/src/main/assets/apps/counter.mini
```

These optional command-line checks were not run for this handover. They
do not replace the CodeAssist build or device checks.

### Updating the Aperture compiler seed

Work on a branch in both repositories. First verify A Mini's bootstrap and
check that Aperture's VM supports the generated bytecode and built-ins.
The source and seed must correspond. From the A Mini checkout

```bash
python selfhost/bootstrap.py --output /tmp/amini-compiler.amb
```

After compatibility checks, copy the matching pair to Aperture. Set
`APERTURE_REPO` to the actual checkout path before running

```bash
cp selfhost/compiler.mini "$APERTURE_REPO/app/src/main/assets/runtime/compiler.mini"
cp /tmp/amini-compiler.amb "$APERTURE_REPO/app/src/main/assets/runtime/compiler.amb"
```

Alternatively, run `scripts/regenerate_seed.py --aperture-repo /path/to/aperture-runtime`
from the A Mini checkout to compile and verify the seed in one step.

Run the Aperture smoke checks and device tests again. If the compiler needs
new VM features, port and test those first. Record the upstream A Mini commit
in the Aperture change. Seed regeneration is currently manual.

### Aperture roadmap

See `TODO.md` for the current list. Planned work includes automated seed
refresh (script added, not yet wired into the build), Android-specific
components, possible Compose migration, startup measurement and bytecode
caching, app export (implemented) and per-app icons (implemented). Decide on
formats and lifecycle behavior before implementing these features.

**Not started:**
- Jetpack Compose migration of the host UI and native component adapter.
- Automated seed refresh wired into the build (script exists; build hook pending).
- Startup measurement and compiled-bytecode caching on device.

## Publishing to GitHub

These steps apply separately to each repository. Push only when the user has
authorized publishing. Never include local environments, generated scratch
files or unrelated changes in a commit.

### Existing checkout

```bash
git status --short --branch
git remote -v
git branch --show-current
git fetch origin
git log --oneline --left-right HEAD...origin/main
```

The expected origin URLs are

- A Mini — `https://github.com/inari-codes/a-mini.git`
- Aperture — `https://github.com/inari-codes/aperture-runtime.git`

If origin is missing, add the correct URL for that checkout with
`git remote add origin URL`. If it points elsewhere, confirm the intended
repository before changing it with `git remote set-url origin URL`.

Review and commit only the intended files

```bash
git diff
git add path/to/file path/to/another-file
git diff --cached
git commit -m "Describe the change"
```

If Git reports an unknown author, set the user's approved identity locally
with `git config --local user.name "Your Name"` and
`git config --local user.email "your-email@example.com"`. Existing commit
authors can help identify the intended identity. Avoid changing global
configuration without permission.

For an authorized push from main

```bash
git push origin main
git status --short --branch
```

For a feature branch, use `git push -u origin BRANCH_NAME` and create a
draft pull request with `gh pr create --draft` if requested. Replace
`BRANCH_NAME` with the actual branch name. Use the `codex/` prefix for
new branches unless the user asks otherwise.

### GitHub CLI and rejected pushes

Check the existing GitHub CLI login with `gh auth status`. If no login is
available, the user can run `gh auth login` and complete the interactive
flow. Never put credentials in source files or messages.

A non-fast-forward rejection means the remote has commits absent locally.
Do not force-push. Start with a clean working tree and inspect the history

```bash
git fetch origin
git log --oneline --left-right HEAD...origin/main
```

When working on main and a rebase is appropriate

```bash
git rebase origin/main
```

Resolve any conflicts deliberately, stage the resolved files and run
`git rebase --continue`. Use `git rebase --abort` to return to the previous
state if the resolution is unclear. Re-run tests after integrating changes,
then `git push origin main`. For a shared branch, consult the user before
rewriting published commits. If the remote advances again, fetch and
reassess. Confirm the final push and branch status in the response.

## Handover checklist for the next AI

- State which repository and commit you are working from.
- Inspect current files and any live CodeAssist project memory before edits.
- Keep the two repositories and their test results distinct.
- Explain unverified platform behavior and record remaining work.
- Commit and push only the changes and repositories the user authorized.

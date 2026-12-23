# Changelog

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

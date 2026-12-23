# Getting started

## Install

A Mini requires Python 3.14 or newer for its desktop tools. From the repository
root, create an environment and install the project.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
amini --version
```

On Windows, activate with `.venv\Scripts\Activate.ps1` in PowerShell. If you
already have a built wheel, install it with `python -m pip install path/to/file.whl`.
Tkinter is needed for desktop windows and may be a separate system package.

## Your first program

Create `hello.mini` with a text editor.

```mini
say "Hello from A Mini!"
let name be "Ada"
show "Hello, " + name
```

Run it from the terminal.

```bash
amini hello.mini
```

The output is

```text
Hello from A Mini!
Hello, Ada
```

A statement normally occupies one line. Indentation helps readers see blocks;
`end` closes a block. A `#` begins a comment outside a string.

## Build a small program

This program counts completed tasks and chooses a message.

```mini
set tasks to ["Read", "Practice", "Build"]
set completed to 0
set index to 0

while index is less than length(tasks)
    say tasks[index]
    set completed to completed + 1
    set index to index + 1
end

if completed is greater than or equal to 3
    say "All tasks complete"
else
    say "Keep going"
end
```

List indexes start at zero. A loop needs to change its condition eventually.
Use `amini --check program.mini` to check syntax and
`amini --type-check program.mini` for optional static type analysis.

## Explore the examples

```bash
amini examples/functions_and_types.mini
amini examples/standard_library.mini
amini --async examples/async_events.mini
amini --allow-gui examples/gui_counter.mini
```

The last example opens a desktop window. See the [GUI guide](desktop-gui.md)
for setup and event handling. See [Android](../android/README.md) for running
A Mini inside an Android app.

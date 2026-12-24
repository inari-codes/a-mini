# Desktop GUI

A Mini uses Tkinter and themed ttk controls on the desktop. Install Tkinter for
your Python installation and run with `--allow-gui`. A graphical desktop is
required. On some Linux distributions Tkinter is packaged as `python3-tk`.

```bash
amini --allow-gui examples/gui_counter.mini
amini --allow-gui examples/gui_apps.mini
```

## Start with the toolkit

The example [gui.mini](../examples/gui.mini) wraps the low-level host functions.
Copy it beside your program or import it from a directory granted with
`--allow-read`.

```mini
import "gui.mini" as gui
set app to gui.create_window("Counter", 360, 220)
set label to gui.label(app, "Count: 0")
set button to gui.button(app, "Add one", "add")
set count to 0
set running to true
while running
    set event to gui.next_event(app)
    if event["type"] is equal to "close"
        set running to false
    else
        if event["type"] is equal to "button" and event["name"] is equal to "add"
            set count to count + 1
            gui.set_text(app, label, "Count: " + to_string(count))
        end
    end
end
gui.close(app)
```

The toolkit also exposes `text_input`, `checkbox`, `set_checked` and
`get_text`. Its event maps contain the event type and the name supplied when
creating the control. Run desktop GUI programs on the main thread.

## Low-level widgets

Call `gui_window` to create a window. Pass a map with `id`, `kind` and `text`
to `gui_widget`. Reuse the ID to update a widget.

```mini
set window to gui_window("Hello", 360, 220)
gui_widget(window, {"id": 1, "kind": "label", "text": "Welcome"})
gui_widget(window, {"id": 2, "kind": "button", "text": "Change"})
set event to gui_next_event(window)
gui_action(window, "value", {"id": 1, "value": "Hello!"})
gui_close(window)
```

Available kinds include `label`, `button`, `input`, `checkbox`, `frame`,
`labelframe`, `notebook`, `combobox`, `spinbox`, `scale`, `progress`, `text`,
`listbox`, `tree`, `separator`, `scrollbar`, `canvas`, `menu`, `message`,
`optionmenu`, `menubutton`, `panedwindow`, `radio`, `toplevel` and the classic
`tk_*` variants (`tk_button`, `tk_label`, `tk_entry`, `tk_checkbutton`,
`tk_radiobutton`, `tk_frame`, `tk_labelframe`, `tk_panedwindow`,
`tk_scale`, `tk_spinbox`).

Classic `tk_*` widgets are painted with the active ttk theme's background and
foreground colors when no explicit `bg`/`fg` is supplied, so they blend into
light and dark themes. Mousewheel scrolling is unified across Linux
(`<Button-4>`/`<Button-5>`), Windows (`<MouseWheel>`, delta / 120) and macOS
(`<MouseWheel>`, raw delta) on scrollable controls (`text`, `listbox`,
`canvas`, `tree`).

A `parent` ID places a widget inside a frame, label frame or notebook.
Notebook children become tabs. Lists, comboboxes and menus take an `items`
list. Trees also accept `columns` and rows in `items`. Trees and listboxes emit
a selection event and a double-click/activate event (`value` holds the
selection). A scrollbar names its `target` ID. Checkbox specs can include
`checked`.

`menubutton`, `menu` and `optionmenu` specs accept `items`; reusing the same
widget ID replaces the item list in place. `scale`, `tk_scale`, `progress` and
`labeledscale` accept `min`/`max`; reusing the ID refreshes the range.

Desktop widgets use pack layout by default. Set `layout` to `"grid"` with
`row`, `column`, optional spans and `sticky` for a grid. Configure container
weights with `gui_action(window, "grid", options)`. Avoid mixing pack and grid
in the same container.

## Events and actions

`gui_next_event(window)` waits for an event map. A widget event has
`{"type": "widget", "id": ...}`. Depending on the control it may also include
`value` or `checked`. A close event has type `"close"`. Inputs send events on
Enter; multiline text sends one on Ctrl+Enter.

| Action | Options and purpose |
| --- | --- |
| `get` | `id`; read the control's current value or selection. |
| `value` | `id` and `value`; update a control. |
| `items` | `id` and `items`; replace list, tree, combobox, menu, menubutton or optionmenu contents. |
| `select` | `id` and `value`; select a tab or list/tree entry. |
| `focus`, `enabled`, `destroy` | `id`; enable also takes a boolean `value`. |
| `show`, `hide` | `id`; show or hide a `toplevel` window. |
| `modal` | `id` and boolean `value`; grab/release input focus on a `toplevel`. |
| `title`, `geometry` | Set window `text` or desktop geometry `value`. |
| `close` | Destroy the root window (use after a `"close"` event to exit). |
| `theme` | List desktop themes; optionally set `name`. |
| `dialog` | `kind`, `title` and `message`. Desktop kinds include info, error, confirm, input, open and save. |
| `after`, `cancel` | Schedule with `id` and nonnegative `milliseconds`, or cancel by ID. |

A timer returns a `{"type": "timer", "id": ...}` event. Use
`gui_text(window, id)` to read text from a widget.

A `toplevel` window is created hidden on close (it emits
`{"type": "widget", "id": ..., "closed": true}`). Use `gui_action(window,
"show", {"id": id})` to reveal it, `"hide"` to withdraw it, `"modal"` to make
it modal, and `gui_close(window)` (or the `close` action) to destroy it. If the
main window's close button is clicked and the script never calls `gui_close`,
use `gui_action(window, "close", {})` to destroy the root and let the process
exit.

## Drawing

`gui_render(window, commands)` draws a list of commands on a canvas. Commands
include `op` and a 24-bit RGB integer `color`. A `clear` sets the background,
`rect` and `round_rect` take `x`, `y`, `width` and `height`, and `text` takes
`x`, `y` and `text`. Text may include `font_size` and `bold`.

```mini
gui_render(window, [{"op": "clear", "color": 16777215}, {"op": "rect", "x": 10, "y": 10, "width": 80, "height": 30, "color": 255}])
```

Android uses native views with platform-specific behavior. See the
[Android guide](../android/README.md) for differences.

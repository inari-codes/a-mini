"""Desktop GUI adapter using Tk and themed ttk controls.

Supports Linux (X11/Wayland via Tk), Windows (with HiDPI awareness and native
themes), and macOS (Aqua theme, Command shortcuts, and app-menu hooks).
"""

from __future__ import annotations

from collections import deque
import sys


SUPPORTED_WIDGET_KINDS = frozenset(
    {
        # Core themed ttk widgets
        "label",
        "button",
        "input",
        "checkbox",
        "frame",
        "labelframe",
        "notebook",
        "combobox",
        "scale",
        "progress",
        "separator",
        "tree",
        "spinbox",
        "scrollbar",
        # Additional ttk widgets
        "radio",
        "radiobutton",
        "panedwindow",
        "sizegrip",
        "menubutton",
        "labeledscale",
        # Classic tk widgets
        "text",
        "listbox",
        "canvas",
        "menu",
        "message",
        "optionmenu",
        "toplevel",
        "tk_panedwindow",
        "tk_scale",
        "tk_spinbox",
        "tk_button",
        "tk_label",
        "tk_frame",
        "tk_labelframe",
        "tk_entry",
        "tk_checkbutton",
        "tk_radiobutton",
    }
)

CONTAINER_KINDS = frozenset(
    {
        "frame",
        "labelframe",
        "notebook",
        "panedwindow",
        "toplevel",
        "tk_frame",
        "tk_labelframe",
        "tk_panedwindow",
    }
)

# Classic tk widgets that honor both background and foreground; theme colors
# are applied to these (other classic widgets still get relief/bd applied).
CLASSIC_COLOR_WIDGETS = frozenset(
    {
        "text",
        "listbox",
        "canvas",
        "message",
        "tk_button",
        "tk_label",
        "tk_entry",
        "tk_checkbutton",
        "tk_radiobutton",
        "tk_frame",
        "tk_labelframe",
    }
)


def detect_platform(platform: str | None = None) -> str:
    """Normalize ``sys.platform`` to ``'windows'``, ``'macos'``, or ``'linux'``."""
    raw = sys.platform if platform is None else platform
    if raw == "win32" or raw.startswith("win"):
        return "windows"
    if raw in ("darwin", "macos"):
        return "macos"
    return "linux"


def preferred_themes(platform: str | None = None) -> tuple[str, ...]:
    """Return ordered preferred ttk themes for the target platform."""
    os_name = detect_platform(platform)
    if os_name == "macos":
        return ("aqua", "clam", "default")
    if os_name == "windows":
        return ("vista", "xpnative", "winnative", "clam", "default")
    return ("clam", "alt", "default")


def primary_modifier(platform: str | None = None) -> str:
    """Return the Tk event modifier for primary shortcuts (Command vs Control)."""
    return "Command" if detect_platform(platform) == "macos" else "Control"


def normalize_shortcut(shortcut: str, platform: str | None = None) -> str:
    """Translate portable ``Primary-...`` shortcuts into Tk event sequences."""
    mod = primary_modifier(platform)
    if shortcut.startswith("Primary-"):
        return f"<{mod}-{shortcut[len('Primary-'):]}>"
    if shortcut.startswith("<Primary-"):
        return f"<{mod}-{shortcut[len('<Primary-'):]}"
    if shortcut.startswith("<") and shortcut.endswith(">"):
        return shortcut
    return f"<{shortcut}>"


def _enable_windows_dpi_awareness() -> None:
    """Opt into per-monitor DPI awareness on Windows when available."""
    if detect_platform() != "windows":
        return
    try:
        import ctypes

        try:
            # PROCESS_PER_MONITOR_DPI_AWARE = 2
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        # Never fail window creation because of DPI configuration.
        pass


def _select_theme(style, platform: str | None = None) -> str | None:
    available = set(style.theme_names())
    for candidate in preferred_themes(platform):
        if candidate in available:
            style.theme_use(candidate)
            return candidate
    return style.theme_use() if available else None


class TkWindow:
    def __init__(self, title, width, height):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError as error:
            raise RuntimeError("Tkinter is required for the desktop GUI") from error

        self.tk, self.ttk = tk, ttk
        self.platform = detect_platform()
        if self.platform == "windows":
            _enable_windows_dpi_awareness()

        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            raise RuntimeError(f"Cannot open a Tk desktop window: {error}") from error

        self.root.title(title)
        self.root.geometry(f"{width}x{height}")
        self.style = ttk.Style(self.root)
        self.theme = _select_theme(self.style, self.platform)
        self.style.configure("Mini.TButton", padding=(12, 7))
        self.style.configure("Mini.TEntry", padding=6)
        self.style.configure("Mini.TCheckbutton", padding=5)
        self.style.configure("Mini.TRadiobutton", padding=4)
        self.style.configure("Mini.TMenubutton", padding=(10, 6))

        self.frame = ttk.Frame(self.root, padding=12)
        self.frame.pack(fill="both", expand=True)
        self.widgets = {}
        self.radio_groups = {}
        self._images = []
        self.events = deque()
        self.timers = {}
        self.signal = tk.IntVar(self.root, 0)
        self.canvas = None
        self.menubar = None
        self.closed = False

        self.root.protocol("WM_DELETE_WINDOW", self._request_close)
        if self.platform == "macos":
            self._install_macos_hooks()

    def _install_macos_hooks(self):
        """Integrate cleanly with macOS app menu actions (Cmd+Q, dock reopen)."""
        try:
            self.root.createcommand("tk::mac::Quit", self._request_close)
        except self.tk.TclError:
            pass
        try:
            self.root.createcommand(
                "tk::mac::ReopenApplication",
                lambda: (self.root.deiconify(), self.root.lift()),
            )
        except self.tk.TclError:
            pass

    def _event(self, event):
        self.events.append(event)
        self.signal.set(self.signal.get() + 1)

    def _request_close(self):
        self._event({"type": "close"})
        self.root.withdraw()

    def _parent(self, spec):
        parent = spec.get("parent", -1)
        if parent == -1:
            return self.frame
        kind, control, _ = self.widgets[parent]
        if kind not in CONTAINER_KINDS:
            raise ValueError(
                "Widget parent must be a frame, labelframe, notebook, panedwindow, or toplevel"
            )
        return control

    def _place(self, control, parent, spec):
        if parent != self.frame:
            parent_class = parent.winfo_class()
            if parent_class == "TNotebook":
                parent.add(control, text=spec.get("title", spec["text"] or "Tab"))
                return
            if parent_class in ("TPanedwindow", "Panedwindow"):
                if parent_class == "TPanedwindow":
                    parent.add(control, weight=spec.get("weight", 1))
                else:
                    parent.add(control)
                return

        if spec.get("layout", "pack") == "grid":
            control.grid(
                row=spec.get("row", 0),
                column=spec.get("column", 0),
                rowspan=spec.get("rowspan", 1),
                columnspan=spec.get("columnspan", 1),
                sticky=spec.get("sticky", "ew"),
                padx=spec.get("padx", 4),
                pady=spec.get("pady", 4),
            )
        elif spec.get("layout") == "place":
            control.place(
                x=spec.get("x", 0),
                y=spec.get("y", 0),
                **{
                    k: spec[k]
                    for k in ("width", "height", "relx", "rely", "relwidth", "relheight", "anchor")
                    if k in spec
                },
            )
        else:
            control.pack(
                side=spec.get("side", "top"),
                fill=spec.get("fill", "x"),
                expand=spec.get("expand", False),
                padx=spec.get("padx", 0),
                pady=spec.get("pady", 4),
            )

    def _bind_right_click(self, widget, callback):
        """Bind context/right-click across Linux, Windows, and macOS."""
        if self.platform == "macos":
            widget.bind("<Button-2>", callback)
            widget.bind("<Control-Button-1>", callback)
        else:
            widget.bind("<Button-3>", callback)

    def _bind_mousewheel(self, control):
        """Unify mousewheel scrolling across Linux, Windows and macOS.

        macOS delivers a raw delta on ``<MouseWheel>`` (already in scroll
        units), Windows delivers multiples of 120, and Linux X11 uses
        separate ``<Button-4>`` (up) and ``<Button-5>`` (down) events.
        """
        if self.platform == "macos":
            def on_wheel(event):
                control.yview_scroll(int(-event.delta), "units")
            control.bind("<MouseWheel>", on_wheel)
        elif self.platform == "windows":
            def on_wheel(event):
                control.yview_scroll(int(-event.delta / 120), "units")
            control.bind("<MouseWheel>", on_wheel)
        else:
            def on_up(event):
                control.yview_scroll(-1, "units")
            def on_down(event):
                control.yview_scroll(1, "units")
            control.bind("<Button-4>", on_up)
            control.bind("<Button-5>", on_down)

    def _radio_var(self, group, initial=""):
        var = self.radio_groups.get(group)
        if var is None:
            var = self.tk.StringVar(self.root, initial)
            self.radio_groups[group] = var
        return var

    def _apply_common_options(self, control, kind, spec):
        if "state" in spec and kind not in (
            "combobox",
            "frame",
            "tk_frame",
            "notebook",
            "panedwindow",
            "tk_panedwindow",
            "toplevel",
            "tree",
            "text",
            "listbox",
            "separator",
            "sizegrip",
            "menu",
            "canvas",
            "scrollbar",
        ):
            control.configure(state=spec["state"])
        # Classic tk styling options (ignored by ttk widgets).
        if kind.startswith("tk_") or kind in ("message", "listbox", "canvas", "text"):
            style_opts = {}
            for key in ("bg", "fg", "background", "foreground", "relief", "bd", "borderwidth"):
                if key in spec:
                    style_opts[key] = spec[key]
            # When no explicit color is given, paint classic widgets with the
            # active ttk theme colors so they match light/dark mode instead of
            # keeping the platform default (often stark white on dark themes).
            if kind in CLASSIC_COLOR_WIDGETS:
                if not style_opts.get("bg") and not style_opts.get("background"):
                    theme_bg = self.style.lookup("TLabel", "background")
                    if theme_bg:
                        style_opts["background"] = theme_bg
                if not style_opts.get("fg") and not style_opts.get("foreground"):
                    theme_fg = self.style.lookup("TLabel", "foreground")
                    if theme_fg:
                        style_opts["foreground"] = theme_fg
            if style_opts:
                # Not every classic widget honors every option (e.g. PanedWindow
                # has no foreground, Canvas has no foreground); skip unknowns.
                for key, value in style_opts.items():
                    try:
                        control.configure(**{key: value})
                    except self.tk.TclError:
                        pass

    def widget(self, spec):
        index, kind, text = spec["id"], spec["kind"], spec["text"]
        if kind not in SUPPORTED_WIDGET_KINDS:
            raise ValueError(f"Unknown widget kind: {kind}")

        if index in self.widgets:
            old_kind, control, variable = self.widgets[index]
            if old_kind != kind:
                raise ValueError("A widget cannot change kind")
            if kind in ("input", "tk_entry", "combobox", "spinbox", "tk_spinbox"):
                variable.set(text)
            elif kind in ("scale", "tk_scale", "progress", "labeledscale"):
                variable.set(float(text or 0))
                # Refresh min/max on reconfigure so in-place updates take effect.
                if kind in ("scale", "tk_scale"):
                    control.configure(
                        from_=spec.get("min", control.cget("from_")),
                        to=spec.get("max", control.cget("to")),
                    )
                elif kind == "progress":
                    control.configure(
                        maximum=spec.get("max", control.cget("maximum")),
                    )
                elif kind == "labeledscale":
                    control.configure(
                        from_=spec.get("min", control.cget("from_")),
                        to=spec.get("max", control.cget("to")),
                    )
            elif kind == "text":
                control.delete("1.0", "end")
                control.insert("1.0", text)
            elif kind in (
                "label",
                "tk_label",
                "button",
                "tk_button",
                "checkbox",
                "tk_checkbutton",
                "radio",
                "radiobutton",
                "tk_radiobutton",
                "message",
                "labelframe",
                "tk_labelframe",
            ):
                control.configure(text=text)
                if kind in ("checkbox", "tk_checkbutton"):
                    variable.set(spec.get("checked", False))
                elif kind in ("radio", "radiobutton", "tk_radiobutton") and spec.get("checked"):
                    variable.set(spec.get("value", text))
            elif kind == "toplevel":
                control.title(text)
            elif kind == "optionmenu":
                # Replace the option menu's item list in place.
                menu = control["menu"]
                menu.delete(0, "end")
                choices = spec.get("items", []) or [text]
                for choice in choices:
                    menu.add_command(label=choice, command=lambda c=choice: variable.set(c))
                variable.set(text or choices[0])
            elif kind == "menubutton":
                # Replace the menubutton's drop-down items in place.
                control.configure(text=text)
                menu_name = control.cget("menu")
                menu = (
                    self.root.nametowidget(menu_name)
                    if isinstance(menu_name, str)
                    else menu_name
                )
                menu.delete(0, "end")
                for item in spec.get("items", []):
                    menu.add_command(label=item, command=lambda item=item: notify(item))
            elif kind == "menu":
                # Rebuild a top-level menu's items in place.
                menu = control
                menu.delete(0, "end")
                for item in spec.get("items", []):
                    if item == "---":
                        menu.add_separator()
                    else:
                        menu.add_command(label=item, command=lambda item=item: notify(item))
            return

        parent = self._parent(spec)
        variable = None
        items = spec.get("items", [])

        def notify(value=None):
            event = {"type": "widget", "id": index}
            if value is not None:
                event["value"] = value
            self._event(event)

        # --- Core ttk widgets ---
        if kind == "label":
            control = self.ttk.Label(parent, text=text)
        elif kind == "button":
            control = self.ttk.Button(
                parent, text=text, command=notify, style="Mini.TButton"
            )
        elif kind == "checkbox":
            variable = self.tk.BooleanVar(self.root, spec.get("checked", False))
            control = self.ttk.Checkbutton(
                parent,
                text=text,
                variable=variable,
                command=lambda: self._event(
                    {"type": "widget", "id": index, "checked": bool(variable.get())}
                ),
                style="Mini.TCheckbutton",
            )
        elif kind in ("radio", "radiobutton"):
            group = spec.get("group", "default")
            value = spec.get("value", text)
            variable = self._radio_var(group, value if spec.get("checked") else "")
            if spec.get("checked"):
                variable.set(value)
            control = self.ttk.Radiobutton(
                parent,
                text=text,
                variable=variable,
                value=value,
                command=lambda: notify(variable.get()),
                style="Mini.TRadiobutton",
            )
        elif kind in ("input", "combobox"):
            variable = self.tk.StringVar(self.root, text)
            if kind == "input":
                entry_opts = {"textvariable": variable, "style": "Mini.TEntry"}
                if "show" in spec:
                    entry_opts["show"] = spec["show"]
                control = self.ttk.Entry(parent, **entry_opts)
            else:
                control = self.ttk.Combobox(
                    parent,
                    textvariable=variable,
                    values=items,
                    state=spec.get("state", "readonly"),
                )
                control.bind(
                    "<<ComboboxSelected>>", lambda _event: notify(variable.get())
                )
            control.bind("<Return>", lambda _event: notify(variable.get()))
        elif kind == "frame":
            control = self.ttk.Frame(parent, padding=spec.get("padding", 0))
        elif kind == "labelframe":
            control = self.ttk.LabelFrame(
                parent, text=text, padding=spec.get("padding", 8)
            )
        elif kind == "notebook":
            control = self.ttk.Notebook(parent)
            control.bind(
                "<<NotebookTabChanged>>", lambda _event: notify(control.index("current"))
            )
        elif kind == "panedwindow":
            control = self.ttk.PanedWindow(
                parent, orient=spec.get("orient", "horizontal")
            )
        elif kind == "sizegrip":
            control = self.ttk.Sizegrip(parent)
        elif kind == "menubutton":
            control = self.ttk.Menubutton(
                parent, text=text, style="Mini.TMenubutton"
            )
            menu = self.tk.Menu(control, tearoff=False)
            for item in items:
                menu.add_command(label=item, command=lambda item=item: notify(item))
            control.configure(menu=menu)
        elif kind == "labeledscale":
            variable = self.tk.DoubleVar(self.root, float(text or 0))
            control = self.ttk.LabeledScale(
                parent,
                variable=variable,
                from_=spec.get("min", 0),
                to=spec.get("max", 100),
            )
        elif kind in ("scale", "progress"):
            variable = self.tk.DoubleVar(self.root, float(text or 0))
            if kind == "scale":
                control = self.ttk.Scale(
                    parent,
                    variable=variable,
                    orient=spec.get("orient", "horizontal"),
                    from_=spec.get("min", 0),
                    to=spec.get("max", 100),
                    command=lambda value: notify(float(value)),
                )
            else:
                control = self.ttk.Progressbar(
                    parent,
                    variable=variable,
                    orient=spec.get("orient", "horizontal"),
                    mode=spec.get("mode", "determinate"),
                    maximum=spec.get("max", 100),
                )
        elif kind == "tree":
            columns = spec.get("columns", [])
            control = self.ttk.Treeview(
                parent,
                columns=columns,
                show=spec.get("show", "headings" if columns else "tree"),
            )
            for column in columns:
                control.heading(column, text=column)
            for row in items:
                control.insert(
                    "", "end", values=row if isinstance(row, list) else [row]
                )
            control.bind(
                "<<TreeviewSelect>>", lambda _event: notify(list(control.selection()))
            )
            control.bind(
                "<Double-1>",
                lambda _event: notify(list(control.selection())),
            )
            self._bind_mousewheel(control)
        elif kind == "separator":
            control = self.ttk.Separator(
                parent, orient=spec.get("orient", "horizontal")
            )
        elif kind == "spinbox":
            variable = self.tk.StringVar(self.root, text)
            opts = {
                "textvariable": variable,
                "command": lambda: notify(variable.get()),
            }
            if items:
                opts["values"] = items
            else:
                opts["from_"] = spec.get("min", 0)
                opts["to"] = spec.get("max", 100)
                if "increment" in spec:
                    opts["increment"] = spec["increment"]
            control = self.ttk.Spinbox(parent, **opts)
            control.bind("<Return>", lambda _event: notify(variable.get()))
        elif kind == "scrollbar":
            target = self.widgets[spec["target"]][1]
            vertical = spec.get("orient", "vertical") == "vertical"
            control = self.ttk.Scrollbar(
                parent,
                orient="vertical" if vertical else "horizontal",
                command=target.yview if vertical else target.xview,
            )
            target.configure(
                **{"yscrollcommand" if vertical else "xscrollcommand": control.set}
            )

        # --- Classic tk widgets ---
        elif kind == "text":
            control = self.tk.Text(
                parent,
                height=spec.get("height", 5),
                width=spec.get("width", 40),
                wrap=spec.get("wrap", "word"),
            )
            control.insert("1.0", text)
            submit_seq = normalize_shortcut("Primary-Return", self.platform)
            control.bind(submit_seq, lambda _event: notify(control.get("1.0", "end-1c")))
            if self.platform == "macos":
                control.bind(
                    "<Control-Return>", lambda _event: notify(control.get("1.0", "end-1c"))
                )
            self._bind_mousewheel(control)
        elif kind == "listbox":
            control = self.tk.Listbox(
                parent,
                height=spec.get("height", 5),
                selectmode=spec.get("selectmode", "browse"),
                exportselection=False,
            )
            for item in items:
                control.insert("end", item)
            control.bind(
                "<<ListboxSelect>>", lambda _event: notify(list(control.curselection()))
            )
            control.bind(
                "<Double-Button-1>",
                lambda _event: notify(list(control.curselection())),
            )
            self._bind_mousewheel(control)
        elif kind == "canvas":
            control = self.tk.Canvas(
                parent,
                width=spec.get("width", 300),
                height=spec.get("height", 200),
                highlightthickness=0,
            )
            control.bind(
                "<Button-1>", lambda event: notify({"x": event.x, "y": event.y})
            )
            self._bind_right_click(
                control,
                lambda event: self._event(
                    {"type": "widget", "id": index, "button": "right", "x": event.x, "y": event.y}
                ),
            )
            self._bind_mousewheel(control)
        elif kind == "message":
            control = self.tk.Message(
                parent,
                text=text,
                width=spec.get("width", 320),
            )
        elif kind == "optionmenu":
            default_choice = text or (items[0] if items else "")
            variable = self.tk.StringVar(self.root, default_choice)
            choices = items if items else [default_choice]
            control = self.tk.OptionMenu(
                parent,
                variable,
                *choices,
                command=lambda value: notify(value),
            )
        elif kind == "toplevel":
            control = self.tk.Toplevel(self.root)
            control.title(text)
            if "width" in spec or "height" in spec:
                control.geometry(f"{spec.get('width', 400)}x{spec.get('height', 300)}")
            if spec.get("transient", True):
                control.transient(self.root)
            control.protocol(
                "WM_DELETE_WINDOW",
                lambda: (self._event({"type": "widget", "id": index, "closed": True}), control.withdraw()),
            )
            self.widgets[index] = kind, control, None
            return
        elif kind == "tk_panedwindow":
            control = self.tk.PanedWindow(
                parent,
                orient=spec.get("orient", "horizontal"),
                sashrelief=spec.get("sashrelief", "raised"),
            )
        elif kind == "tk_scale":
            variable = self.tk.DoubleVar(self.root, float(text or 0))
            control = self.tk.Scale(
                parent,
                variable=variable,
                orient=spec.get("orient", "horizontal"),
                from_=spec.get("min", 0),
                to=spec.get("max", 100),
                resolution=spec.get("resolution", 1),
                showvalue=spec.get("showvalue", True),
                tickinterval=spec.get("tickinterval", 0),
                command=lambda value: notify(float(value)),
            )
        elif kind == "tk_spinbox":
            variable = self.tk.StringVar(self.root, text)
            opts = {
                "textvariable": variable,
                "command": lambda: notify(variable.get()),
            }
            if items:
                opts["values"] = items
            else:
                opts["from_"] = spec.get("min", 0)
                opts["to"] = spec.get("max", 100)
                if "increment" in spec:
                    opts["increment"] = spec["increment"]
            control = self.tk.Spinbox(parent, **opts)
            control.bind("<Return>", lambda _event: notify(variable.get()))
        elif kind == "tk_button":
            control = self.tk.Button(parent, text=text, command=notify)
        elif kind == "tk_label":
            control = self.tk.Label(parent, text=text)
        elif kind == "tk_frame":
            control = self.tk.Frame(parent)
        elif kind == "tk_labelframe":
            control = self.tk.LabelFrame(parent, text=text)
        elif kind == "tk_entry":
            variable = self.tk.StringVar(self.root, text)
            entry_opts = {"textvariable": variable}
            if "show" in spec:
                entry_opts["show"] = spec["show"]
            control = self.tk.Entry(parent, **entry_opts)
            control.bind("<Return>", lambda _event: notify(variable.get()))
        elif kind == "tk_checkbutton":
            variable = self.tk.BooleanVar(self.root, spec.get("checked", False))
            control = self.tk.Checkbutton(
                parent,
                text=text,
                variable=variable,
                command=lambda: self._event(
                    {"type": "widget", "id": index, "checked": bool(variable.get())}
                ),
            )
        elif kind == "tk_radiobutton":
            group = spec.get("group", "default")
            value = spec.get("value", text)
            variable = self._radio_var(group, value if spec.get("checked") else "")
            if spec.get("checked"):
                variable.set(value)
            control = self.tk.Radiobutton(
                parent,
                text=text,
                variable=variable,
                value=value,
                command=lambda: notify(variable.get()),
            )
        elif kind == "menu":
            if self.menubar is None:
                self.menubar = self.tk.Menu(self.root, tearoff=False)
                self.root.configure(menu=self.menubar)
            control = self.tk.Menu(self.menubar, tearoff=False)
            for item in items:
                if item == "---":
                    control.add_separator()
                else:
                    control.add_command(label=item, command=lambda item=item: notify(item))
            self.menubar.add_cascade(label=text, menu=control)
            self.widgets[index] = kind, control, None
            return
        else:
            raise ValueError(f"Unknown widget kind: {kind}")

        self._place(control, parent, spec)
        self._apply_common_options(control, kind, spec)
        self.widgets[index] = kind, control, variable

    def text(self, index):
        kind, control, variable = self.widgets[index]
        if kind == "text":
            return control.get("1.0", "end-1c")
        if kind in (
            "input",
            "tk_entry",
            "combobox",
            "spinbox",
            "tk_spinbox",
            "optionmenu",
            "radio",
            "radiobutton",
            "tk_radiobutton",
        ):
            return variable.get()
        if kind in ("scale", "tk_scale", "progress", "labeledscale"):
            return str(variable.get())
        if kind == "toplevel":
            return str(control.title())
        if kind in (
            "label",
            "tk_label",
            "button",
            "tk_button",
            "checkbox",
            "tk_checkbutton",
            "labelframe",
            "tk_labelframe",
            "message",
            "menubutton",
        ):
            return str(control.cget("text"))
        return ""

    def action(self, action, options):
        if action == "platform":
            return {
                "os": self.platform,
                "theme": self.theme,
                "modifier": primary_modifier(self.platform),
            }
        if action == "theme":
            if "name" in options:
                self.style.theme_use(options["name"])
                self.theme = options["name"]
            return list(self.style.theme_names())
        if action == "title":
            self.root.title(options["text"])
        elif action == "geometry":
            self.root.geometry(options["value"])
        elif action == "resizable":
            self.root.resizable(
                bool(options.get("width", True)),
                bool(options.get("height", True)),
            )
        elif action == "minsize":
            self.root.minsize(int(options.get("width", 1)), int(options.get("height", 1)))
        elif action == "maxsize":
            self.root.maxsize(int(options["width"]), int(options["height"]))
        elif action == "topmost":
            self.root.attributes("-topmost", bool(options.get("value", True)))
        elif action == "center":
            self.root.update_idletasks()
            w = self.root.winfo_width()
            h = self.root.winfo_height()
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2)
            self.root.geometry(f"+{x}+{y}")
        elif action == "icon":
            path = options["path"]
            if self.platform == "windows" and path.lower().endswith(".ico"):
                self.root.iconbitmap(path)
            else:
                img = self.tk.PhotoImage(file=path)
                self._images.append(img)
                self.root.iconphoto(True, img)
        elif action == "close":
            # Destroy the root window so the process exits even if the script
            # never called gui_close after receiving a "close" event.
            self.close()
            return None
        elif action == "clipboard_get":
            try:
                return self.root.clipboard_get()
            except self.tk.TclError:
                return ""
        elif action == "clipboard_set":
            self.root.clipboard_clear()
            self.root.clipboard_append(str(options.get("text", "")))
            self.root.update_idletasks()
        elif action == "bind_shortcut":
            seq = normalize_shortcut(options["shortcut"], self.platform)
            event_id = options.get("event", options["shortcut"])
            self.root.bind(
                seq,
                lambda _e, eid=event_id: self._event({"type": "shortcut", "event": eid}),
            )
        elif action == "after":
            index = options["id"]
            delay = options["milliseconds"]
            if (
                type(index) is not int
                or index < 0
                or type(delay) is not int
                or delay < 0
            ):
                raise ValueError(
                    "Timer id and milliseconds must be nonnegative integers"
                )
            if index in self.timers:
                self.root.after_cancel(self.timers.pop(index))

            def fire():
                self.timers.pop(index, None)
                self._event({"type": "timer", "id": index})

            self.timers[index] = self.root.after(delay, fire)
        elif action == "cancel":
            timer = self.timers.pop(options["id"], None)
            if timer is not None:
                self.root.after_cancel(timer)
        elif action == "dialog":
            from tkinter import colorchooser, filedialog, messagebox, simpledialog

            mode = options.get("kind", "info")
            title, message = options.get("title", "A Mini"), options.get("message", "")
            if mode == "open":
                return filedialog.askopenfilename(parent=self.root, title=title)
            if mode == "open_many":
                return list(filedialog.askopenfilenames(parent=self.root, title=title))
            if mode == "save":
                return filedialog.asksaveasfilename(parent=self.root, title=title)
            if mode == "directory":
                return filedialog.askdirectory(parent=self.root, title=title)
            if mode == "color":
                _, hex_color = colorchooser.askcolor(parent=self.root, title=title)
                return hex_color or ""
            if mode == "confirm":
                return messagebox.askyesno(title, message, parent=self.root)
            if mode == "retrycancel":
                return messagebox.askretrycancel(title, message, parent=self.root)
            if mode == "warning":
                messagebox.showwarning(title, message, parent=self.root)
            elif mode == "input":
                return simpledialog.askstring(title, message, parent=self.root)
            elif mode == "integer":
                return simpledialog.askinteger(title, message, parent=self.root)
            elif mode == "float":
                return simpledialog.askfloat(title, message, parent=self.root)
            elif mode == "error":
                messagebox.showerror(title, message, parent=self.root)
            else:
                messagebox.showinfo(title, message, parent=self.root)
        elif action == "grid":
            parent = self._parent(options)
            parent.rowconfigure(
                options.get("row", 0), weight=options.get("row_weight", 0)
            )
            parent.columnconfigure(
                options.get("column", 0), weight=options.get("column_weight", 0)
            )
        elif action in (
            "focus",
            "enabled",
            "value",
            "items",
            "destroy",
            "get",
            "select",
            "draw",
            "show",
            "hide",
            "modal",
        ):
            index = options["id"]
            kind, control, variable = self.widgets[index]
            if action == "get":
                if kind in ("checkbox", "tk_checkbutton"):
                    return bool(variable.get())
                if kind in ("scale", "tk_scale", "progress", "labeledscale"):
                    return variable.get()
                if kind == "listbox":
                    return list(control.curselection())
                if kind == "tree":
                    return list(control.selection())
                if kind == "notebook":
                    return control.index("current") if control.tabs() else -1
                return self.text(index)
            if action == "select":
                if kind == "notebook":
                    control.select(options["value"])
                elif kind == "listbox":
                    control.selection_clear(0, "end")
                    control.selection_set(options["value"])
                elif kind == "tree":
                    control.selection_set(options["value"])
                else:
                    raise ValueError("Widget does not support selection")
            elif action == "draw":
                if kind != "canvas":
                    raise ValueError("Drawing requires a canvas widget")
                self._draw_on(control, options["commands"])
            elif action == "focus":
                control.focus_set()
            elif action == "show":
                if kind != "toplevel":
                    raise ValueError("Only a toplevel can be shown")
                control.deiconify()
            elif action == "hide":
                if kind != "toplevel":
                    raise ValueError("Only a toplevel can be hidden")
                control.withdraw()
            elif action == "modal":
                if kind != "toplevel":
                    raise ValueError("Only a toplevel can be made modal")
                if options.get("value", True):
                    control.grab_set()
                else:
                    control.grab_release()
            elif action == "enabled":
                control.configure(state="normal" if options["value"] else "disabled")
            elif action == "destroy":
                control.destroy()
                del self.widgets[index]
            elif action == "value":
                if variable is not None:
                    variable.set(options["value"])
                elif kind == "text":
                    control.delete("1.0", "end")
                    control.insert("1.0", options["value"])
            elif kind == "combobox":
                control.configure(values=options["items"])
            elif kind in ("spinbox", "tk_spinbox"):
                control.configure(values=options["items"])
            elif kind == "listbox":
                control.delete(0, "end")
                for item in options["items"]:
                    control.insert("end", item)
            elif kind == "tree":
                control.delete(*control.get_children())
                for row in options["items"]:
                    control.insert(
                        "", "end", values=row if isinstance(row, list) else [row]
                    )
        else:
            raise ValueError(f"Unknown GUI action: {action}")
        return None

    def next_event(self):
        while not self.events:
            self.root.wait_variable(self.signal)
        return self.events.popleft()

    def draw(self, commands):
        if self.canvas is None:
            self.canvas = self.tk.Canvas(self.root, highlightthickness=0)
            self.canvas.pack(fill="both", expand=True)
            self.canvas.bind(
                "<Button-1>",
                lambda e: self._event({"type": "pointer", "x": e.x, "y": e.y}),
            )
            self._bind_right_click(
                self.canvas,
                lambda e: self._event(
                    {"type": "pointer", "button": "right", "x": e.x, "y": e.y}
                ),
            )
            self.canvas.bind(
                "<Key>",
                lambda e: self._event({"type": "key", "key": e.keysym, "text": e.char}),
            )
            self.canvas.focus_set()
        self._draw_on(self.canvas, commands)

    def _draw_on(self, canvas, commands):
        canvas.delete("all")
        for command in commands:
            op = command["op"]
            color = f"#{command['color']:06x}"
            if op == "clear":
                canvas.configure(background=color)
            elif op in ("rect", "round_rect"):
                x, y = command["x"], command["y"]
                w, h = command["width"], command["height"]
                r = min(command.get("radius", 8), w / 2, h / 2)
                if op == "round_rect" and r > 0:
                    points = [
                        x + r,
                        y,
                        x + w - r,
                        y,
                        x + w,
                        y,
                        x + w,
                        y + r,
                        x + w,
                        y + h - r,
                        x + w,
                        y + h,
                        x + w - r,
                        y + h,
                        x + r,
                        y + h,
                        x,
                        y + h,
                        x,
                        y + h - r,
                        x,
                        y + r,
                        x,
                        y,
                        x + r,
                        y,
                    ]
                    canvas.create_polygon(points, smooth=True, fill=color, outline="")
                else:
                    canvas.create_rectangle(x, y, x + w, y + h, fill=color, outline="")
            else:
                font = (
                    "TkDefaultFont",
                    command.get("font_size", 16),
                    "bold" if command.get("bold") else "normal",
                )
                canvas.create_text(
                    command["x"],
                    command["y"],
                    text=command["text"],
                    anchor="nw",
                    fill=color,
                    font=font,
                )

    def close(self):
        if not self.closed:
            self.closed = True
            self.root.destroy()

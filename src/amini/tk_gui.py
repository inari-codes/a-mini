"""Desktop GUI adapter using Tk and themed ttk controls."""

from collections import deque


class TkWindow:
    def __init__(self, title, width, height):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError as error:
            raise RuntimeError("Tkinter is required for the desktop GUI") from error

        self.tk, self.ttk = tk, ttk
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            raise RuntimeError(f"Cannot open a Tk desktop window: {error}") from error
        self.root.title(title)
        self.root.geometry(f"{width}x{height}")
        self.style = ttk.Style(self.root)
        if "clam" in self.style.theme_names():
            self.style.theme_use("clam")
        self.style.configure("Mini.TButton", padding=(12, 7))
        self.style.configure("Mini.TEntry", padding=6)
        self.style.configure("Mini.TCheckbutton", padding=5)
        self.frame = ttk.Frame(self.root, padding=12)
        self.frame.pack(fill="both", expand=True)
        self.widgets = {}
        self.events = deque()
        self.timers = {}
        self.signal = tk.IntVar(self.root, 0)
        self.canvas = None
        self.menubar = None
        self.closed = False
        self.root.protocol("WM_DELETE_WINDOW", self._request_close)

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
        if kind not in ("frame", "labelframe", "notebook"):
            raise ValueError("Widget parent must be a frame or notebook")
        return control

    def _place(self, control, parent, spec):
        if parent != self.frame and parent.winfo_class() == "TNotebook":
            parent.add(control, text=spec.get("title", spec["text"] or "Tab"))
        elif spec.get("layout", "pack") == "grid":
            control.grid(
                row=spec.get("row", 0),
                column=spec.get("column", 0),
                rowspan=spec.get("rowspan", 1),
                columnspan=spec.get("columnspan", 1),
                sticky=spec.get("sticky", "ew"),
                padx=spec.get("padx", 4),
                pady=spec.get("pady", 4),
            )
        else:
            control.pack(
                side=spec.get("side", "top"),
                fill=spec.get("fill", "x"),
                expand=spec.get("expand", False),
                padx=spec.get("padx", 0),
                pady=spec.get("pady", 4),
            )

    def widget(self, spec):
        index, kind, text = spec["id"], spec["kind"], spec["text"]
        if index in self.widgets:
            old_kind, control, variable = self.widgets[index]
            if old_kind != kind:
                raise ValueError("A widget cannot change kind")
            if kind in ("input", "combobox", "spinbox", "scale", "progress"):
                variable.set(
                    text
                    if kind in ("input", "combobox", "spinbox")
                    else float(text or 0)
                )
            elif kind == "text":
                control.delete("1.0", "end")
                control.insert("1.0", text)
            elif kind in ("label", "button", "checkbox"):
                control.configure(text=text)
                if kind == "checkbox":
                    variable.set(spec.get("checked", False))
            return

        parent = self._parent(spec)
        variable = None
        items = spec.get("items", [])

        def notify(value=None):
            event = {"type": "widget", "id": index}
            if value is not None:
                event["value"] = value
            self._event(event)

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
        elif kind in ("input", "combobox"):
            variable = self.tk.StringVar(self.root, text)
            if kind == "input":
                control = self.ttk.Entry(
                    parent, textvariable=variable, style="Mini.TEntry"
                )
            else:
                control = self.ttk.Combobox(
                    parent,
                    textvariable=variable,
                    values=items,
                    state=spec.get("state", "readonly"),
                )
                control.bind(
                    "<<ComboboxSelected>>", lambda event: notify(variable.get())
                )
            control.bind("<Return>", lambda event: notify(variable.get()))
        elif kind == "frame":
            control = self.ttk.Frame(parent, padding=spec.get("padding", 0))
        elif kind == "labelframe":
            control = self.ttk.LabelFrame(
                parent, text=text, padding=spec.get("padding", 8)
            )
        elif kind == "notebook":
            control = self.ttk.Notebook(parent)
            control.bind(
                "<<NotebookTabChanged>>", lambda event: notify(control.index("current"))
            )
        elif kind in ("scale", "progress"):
            variable = self.tk.DoubleVar(self.root, float(text or 0))
            if kind == "scale":
                control = self.ttk.Scale(
                    parent,
                    variable=variable,
                    from_=spec.get("min", 0),
                    to=spec.get("max", 100),
                    command=lambda value: notify(float(value)),
                )
            else:
                control = self.ttk.Progressbar(
                    parent, variable=variable, maximum=spec.get("max", 100)
                )
        elif kind == "text":
            control = self.tk.Text(
                parent, height=spec.get("height", 5), width=spec.get("width", 40)
            )
            control.insert("1.0", text)
            control.bind(
                "<Control-Return>", lambda event: notify(control.get("1.0", "end-1c"))
            )
        elif kind == "listbox":
            control = self.tk.Listbox(
                parent, height=spec.get("height", 5), exportselection=False
            )
            for item in items:
                control.insert("end", item)
            control.bind(
                "<<ListboxSelect>>", lambda event: notify(list(control.curselection()))
            )
        elif kind == "tree":
            columns = spec.get("columns", [])
            control = self.ttk.Treeview(
                parent, columns=columns, show="headings" if columns else "tree"
            )
            for column in columns:
                control.heading(column, text=column)
            for row in items:
                control.insert(
                    "", "end", values=row if isinstance(row, list) else [row]
                )
            control.bind(
                "<<TreeviewSelect>>", lambda event: notify(list(control.selection()))
            )
        elif kind == "separator":
            control = self.ttk.Separator(
                parent, orient=spec.get("orient", "horizontal")
            )
        elif kind == "spinbox":
            variable = self.tk.StringVar(self.root, text)
            control = self.ttk.Spinbox(
                parent,
                textvariable=variable,
                from_=spec.get("min", 0),
                to=spec.get("max", 100),
                command=lambda: notify(variable.get()),
            )
            control.bind("<Return>", lambda event: notify(variable.get()))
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
        elif kind == "menu":
            if self.menubar is None:
                self.menubar = self.tk.Menu(self.root, tearoff=False)
                self.root.configure(menu=self.menubar)
            control = self.tk.Menu(self.menubar, tearoff=False)
            for item in items:
                control.add_command(label=item, command=lambda item=item: notify(item))
            self.menubar.add_cascade(label=text, menu=control)
            self.widgets[index] = kind, control, None
            return
        else:
            raise ValueError(f"Unknown widget kind: {kind}")
        self._place(control, parent, spec)
        if "state" in spec and kind not in (
            "combobox",
            "frame",
            "notebook",
            "tree",
            "text",
            "listbox",
            "separator",
        ):
            control.configure(state=spec["state"])
        self.widgets[index] = kind, control, variable

    def text(self, index):
        kind, control, variable = self.widgets[index]
        if kind == "text":
            return control.get("1.0", "end-1c")
        if kind in ("input", "combobox", "spinbox"):
            return variable.get()
        if kind in ("scale", "progress"):
            return str(variable.get())
        if kind in ("label", "button", "checkbox", "labelframe"):
            return str(control.cget("text"))
        return ""

    def action(self, action, options):
        if action == "theme":
            if "name" in options:
                self.style.theme_use(options["name"])
            return list(self.style.theme_names())
        if action == "title":
            self.root.title(options["text"])
        elif action == "geometry":
            self.root.geometry(options["value"])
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
            from tkinter import filedialog, messagebox, simpledialog

            mode = options.get("kind", "info")
            title, message = options.get("title", "A Mini"), options.get("message", "")
            if mode == "open":
                return filedialog.askopenfilename(parent=self.root, title=title)
            if mode == "save":
                return filedialog.asksaveasfilename(parent=self.root, title=title)
            if mode == "confirm":
                return messagebox.askyesno(title, message, parent=self.root)
            if mode == "input":
                return simpledialog.askstring(title, message, parent=self.root)
            if mode == "error":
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
        ):
            index = options["id"]
            kind, control, variable = self.widgets[index]
            if action == "get":
                if kind == "checkbox":
                    return bool(variable.get())
                if kind in ("scale", "progress"):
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

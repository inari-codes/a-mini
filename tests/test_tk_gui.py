from pathlib import Path

from amini import Capabilities, PythonHostServices, run_file


class WidgetHost(PythonHostServices):
    def __init__(self):
        super().__init__()
        self.widgets = {}
        self.events = iter(
            [
                {"type": "widget", "id": 3},
                {"type": "widget", "id": 4, "checked": True},
                {"type": "widget", "id": 5},
                {"type": "widget", "id": 6},
                {"type": "close"},
            ]
        )
        self.closed = False

    def gui_create_window(self, title, width, height, capabilities):
        return 1

    def gui_widget(self, window, spec, capabilities):
        self.widgets[spec["id"]] = dict(spec)

    def gui_text(self, window, widget, capabilities):
        if widget == 5:
            return "Ada"
        return self.widgets[widget]["text"]

    def gui_next_event(self, window, capabilities):
        return next(self.events)

    def gui_close(self, window, capabilities):
        self.closed = True


def test_demo_widget_events():
    root = Path(__file__).resolve().parents[1]
    host = WidgetHost()
    run_file(
        root / "examples/gui_demo.mini",
        capabilities=Capabilities(allow_gui=True, read_roots=(root / "examples",)),
        host=host,
    )
    assert host.closed
    assert host.widgets[2]["text"] == "Button clicks: 1"
    assert host.widgets[4]["checked"] is True
    assert host.widgets[7]["text"] == "Status: Hello, Ada"


class ApplicationHost(WidgetHost):
    def __init__(self):
        super().__init__()
        self.events = iter(
            [
                {"type": "widget", "id": 5},
                {"type": "widget", "id": 0, "value": "Close"},
            ]
        )
        self.actions = []

    def gui_action(self, window, action, options, capabilities):
        self.actions.append((action, options))

    def gui_text(self, window, widget, capabilities):
        return "Write tests"


def test_extended_application_example():
    root = Path(__file__).resolve().parents[1]
    host = ApplicationHost()
    run_file(
        root / "examples/gui_apps.mini",
        capabilities=Capabilities(allow_gui=True),
        host=host,
    )
    assert host.closed
    assert host.widgets[1]["kind"] == "notebook"
    assert ("items", {"id": 6, "items": [["Write tests"]]}) in host.actions
    assert ("value", {"id": 4, "value": ""}) in host.actions


def test_tk_controls_when_display_is_available():
    import pytest

    from amini.tk_gui import TkWindow

    try:
        window = TkWindow("A Mini test", 400, 300)
    except RuntimeError as error:
        pytest.skip(str(error))
    window.root.withdraw()
    try:
        for spec in [
            {"id": 0, "kind": "frame", "text": ""},
            {"id": 1, "kind": "button", "text": "Run", "parent": 0},
            {"id": 2, "kind": "input", "text": "Ada", "parent": 0},
            {"id": 3, "kind": "checkbox", "text": "Enabled", "parent": 0},
            {
                "id": 4,
                "kind": "tree",
                "text": "",
                "columns": ["Name"],
                "items": [["Ada"]],
                "parent": 0,
            },
            {"id": 5, "kind": "scrollbar", "text": "", "target": 4, "parent": 0},
            {"id": 6, "kind": "canvas", "text": "", "parent": 0},
            {"id": 7, "kind": "menu", "text": "File", "items": ["Exit"]},
        ]:
            window.widget(spec)
        window.root.update_idletasks()
        window.events.clear()
        window.widgets[1][1].invoke()
        assert window.next_event() == {"type": "widget", "id": 1}
        window.widgets[3][1].invoke()
        assert window.next_event() == {"type": "widget", "id": 3, "checked": True}
        assert window.text(2) == "Ada"
        window.action("items", {"id": 4, "items": [["Grace"]]})
        window.action("after", {"id": 42, "milliseconds": 0})
        assert window.next_event() == {"type": "timer", "id": 42}
    finally:
        window.close()


def test_cross_platform_helpers():
    from amini.tk_gui import (
        CONTAINER_KINDS,
        SUPPORTED_WIDGET_KINDS,
        detect_platform,
        normalize_shortcut,
        preferred_themes,
        primary_modifier,
    )

    assert detect_platform("linux") == "linux"
    assert detect_platform("win32") == "windows"
    assert detect_platform("darwin") == "macos"

    assert primary_modifier("linux") == "Control"
    assert primary_modifier("win32") == "Control"
    assert primary_modifier("darwin") == "Command"

    assert normalize_shortcut("Primary-Return", "linux") == "<Control-Return>"
    assert normalize_shortcut("Primary-Return", "win32") == "<Control-Return>"
    assert normalize_shortcut("Primary-Return", "darwin") == "<Command-Return>"
    assert normalize_shortcut("<Primary-s>", "darwin") == "<Command-s>"
    assert normalize_shortcut("<Escape>", "linux") == "<Escape>"

    assert preferred_themes("macos")[0] == "aqua"
    assert preferred_themes("windows")[0] == "vista"
    assert preferred_themes("linux")[0] == "clam"

    for kind in (
        "radio",
        "radiobutton",
        "panedwindow",
        "sizegrip",
        "menubutton",
        "labeledscale",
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
    ):
        assert kind in SUPPORTED_WIDGET_KINDS
    assert {"panedwindow", "toplevel", "tk_panedwindow", "tk_frame", "tk_labelframe"} <= CONTAINER_KINDS


def test_extended_tk_and_ttk_widgets_when_display_is_available():
    import pytest

    from amini.tk_gui import TkWindow

    try:
        window = TkWindow("A Mini extended test", 500, 400)
    except RuntimeError as error:
        pytest.skip(str(error))
    window.root.withdraw()
    try:
        for spec in [
            {"id": 10, "kind": "panedwindow", "text": "", "orient": "horizontal"},
            {"id": 11, "kind": "frame", "text": "", "parent": 10},
            {"id": 12, "kind": "radio", "text": "One", "group": "g", "value": "1", "parent": 11},
            {"id": 13, "kind": "radio", "text": "Two", "group": "g", "value": "2", "parent": 11},
            {"id": 14, "kind": "menubutton", "text": "Options", "items": ["A", "B"], "parent": 11},
            {"id": 15, "kind": "sizegrip", "text": "", "parent": 11},
            {"id": 16, "kind": "message", "text": "Hello message", "parent": 11},
            {"id": 17, "kind": "optionmenu", "text": "Red", "items": ["Red", "Blue"], "parent": 11},
            {"id": 18, "kind": "tk_scale", "text": "10", "min": 0, "max": 50, "parent": 11},
            {"id": 19, "kind": "tk_spinbox", "text": "a", "items": ["a", "b"], "parent": 11},
            {"id": 20, "kind": "tk_button", "text": "Classic", "bg": "#222222", "fg": "#ffffff", "parent": 11},
            {"id": 21, "kind": "tk_label", "text": "Classic label", "parent": 11},
            {"id": 22, "kind": "tk_entry", "text": "secret", "show": "*", "parent": 11},
            {"id": 23, "kind": "tk_checkbutton", "text": "Flag", "parent": 11},
            {"id": 24, "kind": "tk_radiobutton", "text": "R1", "group": "tg", "value": "r1", "parent": 11},
            {"id": 25, "kind": "labeledscale", "text": "5", "min": 0, "max": 10, "parent": 11},
            {"id": 26, "kind": "toplevel", "text": "Child", "width": 200, "height": 150},
            {"id": 27, "kind": "tk_panedwindow", "text": "", "parent": 26},
            {"id": 28, "kind": "tk_frame", "text": "", "parent": 27},
            {"id": 29, "kind": "tk_labelframe", "text": "Box", "parent": 28},
        ]:
            window.widget(spec)
        window.root.update_idletasks()
        window.events.clear()
        window.widgets[13][1].invoke()
        assert window.next_event() == {"type": "widget", "id": 13, "value": "2"}
        assert window.text(12) == "2"
        assert window.text(17) == "Red"
        assert window.text(22) == "secret"
        assert window.action("platform", {})["os"] in ("linux", "windows", "macos")
        window.action("value", {"id": 17, "value": "Blue"})
        assert window.text(17) == "Blue"
    finally:
        window.close()

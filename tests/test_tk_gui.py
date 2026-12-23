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

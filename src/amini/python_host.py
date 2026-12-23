"""Default Python desktop host adapter for A Mini."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .capabilities import Capabilities
from .host import HostServices
from .module_paths import package_path


class _PythonTextFile:
    def __init__(self, path, mode):
        self.path = path
        self.mode = mode
        self.file = None
        self.existing_size_bytes = 0

    def open(self):
        if self.mode == "a" and self.path.exists():
            self.existing_size_bytes = self.path.stat().st_size
        self.file = self.path.open(self.mode, encoding="utf-8")
        return self

    def read(self, size):
        return self.file.read(size)

    def write(self, value):
        self.file.write(value)

    def close(self):
        if self.file is not None:
            self.file.close()


class PythonHostServices(HostServices):
    """Desktop adapter that preserves the CLI's explicit capability model."""

    def __init__(self):
        self._gui_windows = {}
        self._next_gui_handle = 1

    def default_capabilities(self, module_path=None):
        if module_path is None:
            return Capabilities()
        path = Path(module_path).resolve()
        return Capabilities(read_roots=(path.parent,))

    def module_context(self, module_path):
        if module_path is None:
            return None, ()
        path = Path(module_path).resolve()
        return path.parent, (path,)

    def open_text_file(self, path, mode, base_path, capabilities):
        permission = "read" if mode == "r" else "write"
        resolved = capabilities.resolve_path(path, base_path, permission)
        return _PythonTextFile(resolved, mode)

    def load_module(self, path, base_path, capabilities, max_bytes):
        if base_path is None:
            raise PermissionError(
                "Imports require running from a file or setting module_path"
            )
        resolved = capabilities.resolve_path(package_path(path, base_path), base_path, "read")
        with resolved.open("rb") as module_file:
            contents = module_file.read(max_bytes + 1)
        if len(contents) > max_bytes:
            raise ValueError(f"Imported file exceeds {max_bytes} byte limit")
        return resolved, contents.decode("utf-8"), resolved.parent

    def get_environment(self, name, default):
        return os.environ.get(name, default)

    def utc_now(self):
        return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")

    def http_request(self, url, method, body, capabilities):
        if len(url.encode("utf-8")) > 8192:
            raise ValueError("URL exceeds the 8192 byte limit")
        parts = urlsplit(url)
        hostname = parts.hostname
        if (
            parts.scheme not in ("http", "https")
            or not hostname
            or parts.username
            or parts.password
        ):
            raise ValueError(
                "URL must be HTTP(S), include a hostname, and omit user information"
            )
        if not capabilities.allows_network_host(hostname):
            raise PermissionError(
                f"network access is not permitted for host '{hostname}'"
            )
        encoded_body = None if body is None else body.encode("utf-8")
        limit = capabilities.max_network_response_bytes
        if encoded_body is not None and len(encoded_body) > limit:
            raise ValueError("request body exceeds network byte limit")
        headers = {"Content-Type": "text/plain; charset=utf-8"} if method == "POST" else {}
        request = Request(url, data=encoded_body, headers=headers, method=method)

        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, response_headers, new_url):
                return None

        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=capabilities.network_timeout_seconds) as response:
            response_bytes = response.read(limit + 1)
        if len(response_bytes) > limit:
            raise ValueError("network response exceeds byte limit")
        return response_bytes.decode("utf-8")

    def gui_create_window(self, title, width, height, capabilities):
        if not getattr(capabilities, "allow_gui", False):
            raise PermissionError("GUI access is not permitted by the host")
        from .tk_gui import TkWindow

        window = TkWindow(title, width, height)
        handle = self._next_gui_handle
        self._next_gui_handle += 1
        self._gui_windows[handle] = window
        return handle

    def _get_gui_window(self, handle, capabilities):
        if not getattr(capabilities, "allow_gui", False):
            raise PermissionError("GUI access is not permitted by the host")
        try:
            return self._gui_windows[handle]
        except KeyError as error:
            raise ValueError(f"unknown GUI window handle {handle}") from error

    def gui_render(self, window, commands, capabilities):
        self._get_gui_window(window, capabilities).draw(commands)

    def gui_widget(self, window, spec, capabilities):
        self._get_gui_window(window, capabilities).widget(spec)

    def gui_text(self, window, widget, capabilities):
        return self._get_gui_window(window, capabilities).text(widget)

    def gui_action(self, window, action, options, capabilities):
        return self._get_gui_window(window, capabilities).action(action, options)

    def gui_next_event(self, window, capabilities):
        return self._get_gui_window(window, capabilities).next_event()

    def gui_close(self, window, capabilities):
        if not getattr(capabilities, "allow_gui", False):
            raise PermissionError("GUI access is not permitted by the host")
        existing = self._gui_windows.pop(window, None)
        if existing is not None:
            existing.close()

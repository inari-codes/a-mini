"""Portable host-service interface for A Mini runtimes."""

from __future__ import annotations


class HostServices:
    """Platform boundary used by the interpreter and bytecode VMs.

    An OS, embedded, browser, or in-memory port can implement this interface.
    Paths and module identities remain opaque to the language runtime.

    ``open_text_file`` returns a backend with ``open()``, ``read(size)``,
    ``write(text)``, and ``close()`` methods plus an ``existing_size_bytes``
    value for append-mode quota checks. Host operations must enforce the
    capability object they accept; the portable runtime enforces language
    limits around the returned values.

    GUI handles are positive integers local to a host. ``gui_render`` accepts
    A Mini-built drawing commands: ``clear`` has a 24-bit RGB color; ``rect`` adds
    integer ``x``, ``y``, ``width``, ``height``, and color; ``text`` adds integer
    ``x`` and ``y``, a string, and color. Coordinates start at the surface's upper
    left. ``gui_next_event`` blocks until raw input arrives and returns a
    JSON-compatible map. Pointer events include integer ``x`` and ``y`` coordinates
    and represent button presses, not motion. Key events include string ``key`` and
    ``text`` fields; close events have type ``close``. Closing an already closed
    window should be safe. Widget hosts also accept widget specifications with
    ``id``, ``kind``, ``text``, and optional ``event`` and ``checked`` fields.
    Widget events carry ``type: widget`` and ``id``. Text can be read with
    ``gui_text``.
    """

    def default_capabilities(self, module_path=None):
        raise NotImplementedError

    def module_context(self, module_path):
        """Return ``(base_path, import_stack)`` for a source identity."""
        if module_path is None:
            return None, ()
        return module_path, (module_path,)

    def open_text_file(self, path, mode, base_path, capabilities):
        raise NotImplementedError

    def load_module(self, path, base_path, capabilities, max_bytes):
        """Return ``(identity, source_text, imported_module_base)``."""
        raise NotImplementedError

    def get_environment(self, name, default):
        raise NotImplementedError

    def utc_now(self):
        raise NotImplementedError

    def http_request(self, url, method, body, capabilities):
        raise NotImplementedError

    def _gui_unavailable(self):
        raise NotImplementedError("This host does not provide a GUI backend")

    def gui_create_window(self, title, width, height, capabilities):
        return self._gui_unavailable()

    def gui_render(self, window, commands, capabilities):
        return self._gui_unavailable()

    def gui_widget(self, window, spec, capabilities):
        return self._gui_unavailable()

    def gui_text(self, window, widget, capabilities):
        return self._gui_unavailable()

    def gui_action(self, window, action, options, capabilities):
        return self._gui_unavailable()

    def gui_next_event(self, window, capabilities):
        """Block until the next event; return a JSON-compatible event map."""
        return self._gui_unavailable()

    def gui_close(self, window, capabilities):
        return self._gui_unavailable()


def default_host():
    """Load the optional desktop adapter only when a host isn't supplied."""
    from .python_host import PythonHostServices

    return PythonHostServices()

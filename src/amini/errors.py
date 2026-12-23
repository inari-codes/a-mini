from .ast_nodes import SourceLocation


class MiniRuntimeError(Exception):
    def __init__(self, message: str, location: SourceLocation) -> None:
        self.message = message
        self.location = location
        self.filename = None
        self.source = None
        self.frames = []
        super().__init__(f"{message} at line {location.line}, column {location.column}")

    def attach_source(self, filename, source):
        if self.filename is None:
            self.filename, self.source = filename, source
        return self

    def add_frame(self, name, location, filename=None):
        self.frames.append((name, location, filename))


def format_diagnostic(error, filename, source=None):
    """Render a source excerpt and any A Mini call frames for the CLI."""
    location = getattr(error, "location", None)
    line = location.line if location else getattr(error, "line", None)
    column = location.column if location else getattr(error, "column", None)
    if line is None or column is None:
        return f"{filename}: {error}"
    filename = getattr(error, "filename", None) or filename
    source = getattr(error, "source", None) or source
    message = getattr(error, "message", None) or str(error).rsplit(" at line ", 1)[0]
    lines = [f"{filename}:{line}:{column}: {message}"]
    if source:
        source_lines = source.splitlines()
        if 0 < line <= len(source_lines):
            lines.extend(
                (f"  {source_lines[line - 1]}", "  " + " " * (column - 1) + "^")
            )
    for name, frame_location, frame_file in getattr(error, "frames", ()):
        lines.append(
            f"  in {name} ({frame_file or filename}:{frame_location.line}:{frame_location.column})"
        )
    return "\n".join(lines)

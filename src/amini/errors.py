from .ast_nodes import SourceLocation


class MiniRuntimeError(Exception):
    def __init__(self, message: str, location: SourceLocation) -> None:
        self.location = location
        super().__init__(f"{message} at line {location.line}, column {location.column}")

import json
import math

from .ast_nodes import (
    AssignmentStatement,
    AwaitExpression,
    BinaryExpression,
    BinaryOperator,
    BooleanLiteral,
    CallExpression,
    ExpressionStatement,
    FunctionDefinitionStatement,
    IfStatement,
    ImportStatement,
    IndexExpression,
    ListExpression,
    MapExpression,
    NameExpression,
    NullLiteral,
    NumberLiteral,
    Program,
    ReturnStatement,
    SayStatement,
    SourceLocation,
    SpawnExpression,
    StringLiteral,
    ThrowStatement,
    TryStatement,
    TypeReference,
    UnaryExpression,
    UnaryOperator,
    WhileStatement,
    WithStatement,
)
from .errors import MiniRuntimeError

DEFAULT_MAX_STEPS = 100_000
DEFAULT_MAX_CALL_DEPTH = 64
DEFAULT_MAX_IMPORT_DEPTH = 32
DEFAULT_MAX_EXPRESSION_DEPTH = 128
DEFAULT_MAX_COLLECTION_ITEMS = 100_000
DEFAULT_MAX_STRING_BYTES = 1_048_576
DEFAULT_MAX_INTEGER_BITS = 4_096
DEFAULT_MAX_TOTAL_COLLECTION_ITEMS = 250_000
DEFAULT_MAX_TOTAL_STRING_BYTES = 64 * 1_048_576
DEFAULT_MAX_OUTPUT_BYTES = 64 * 1_048_576
DEFAULT_MAX_SOURCE_BYTES = 10 * 1_048_576
DEFAULT_MAX_TOTAL_SOURCE_BYTES = 32 * 1_048_576
STANDARD_LIBRARY_BUILTINS = frozenset(
    {
        "open",
        "read",
        "write",
        "json_encode",
        "json_decode",
        "sleep",
        "emit",
        "receive",
        "http_get",
        "http_post",
        "gui_window",
        "gui_render",
        "gui_widget",
        "gui_text",
        "gui_action",
        "gui_next_event",
        "gui_close",
        "to_string",
        "parse_int",
        "parse_float",
        "utc_now",
        "env",
        "length",
        "lower",
        "upper",
        "trim",
        "split",
        "join",
        "replace",
        "starts_with",
        "ends_with",
        "contains",
        "get",
        "has_key",
        "merge",
        "append",
        "extend",
        "remove",
        "sort",
        "reverse",
        "keys",
        "values",
        "range",
        "unique",
        "slice",
    }
)


class _ExecutionBudget:
    def __init__(
        self,
        max_steps: int,
        max_call_depth: int,
        max_import_depth: int,
        max_expression_depth: int,
        max_collection_items: int,
        max_string_bytes: int,
        max_integer_bits: int,
        max_total_collection_items: int,
        max_total_string_bytes: int,
        max_output_bytes: int,
        max_source_bytes: int,
        max_total_source_bytes: int,
    ) -> None:
        self.max_steps = max_steps
        self.max_call_depth = max_call_depth
        self.max_import_depth = max_import_depth
        self.max_expression_depth = max_expression_depth
        self.max_collection_items = max_collection_items
        self.max_string_bytes = max_string_bytes
        self.max_integer_bits = max_integer_bits
        self.max_total_collection_items = max_total_collection_items
        self.max_total_string_bytes = max_total_string_bytes
        self.max_output_bytes = max_output_bytes
        self.max_source_bytes = max_source_bytes
        self.max_total_source_bytes = max_total_source_bytes
        self.source_bytes = 0
        self.output_bytes = 0
        self.collection_items = 0
        self.string_bytes = 0
        self.steps = 0
        self.call_depth = 0
        self.expression_depth = 0


class _FileResource:
    def __init__(self, backend, mode: str, max_file_bytes: int) -> None:
        self.backend = backend
        self.mode = mode
        self.max_file_bytes = max_file_bytes
        self.bytes_read = 0
        self.bytes_written = 0
        self.was_opened = False
        self.is_open = False

    def open(self):
        if self.was_opened:
            raise ValueError("file resource can only be opened once")
        self.backend.open()
        self.is_open = True
        if self.mode == "a":
            self.bytes_written = self.backend.existing_size_bytes
            if self.bytes_written > self.max_file_bytes:
                self.close()
                raise ValueError(f"file exceeds {self.max_file_bytes} byte limit")
        self.was_opened = True
        return self

    def close(self) -> None:
        self.backend.close()
        self.is_open = False

    def read(self) -> str:
        if not self.is_open:
            raise ValueError("file resource is closed")
        if self.mode != "r":
            raise ValueError("file resource was not opened for reading")
        remaining = self.max_file_bytes - self.bytes_read
        value = self.backend.read(remaining + 1)
        byte_count = len(value.encode("utf-8"))
        if byte_count > remaining:
            raise ValueError(f"file exceeds {self.max_file_bytes} byte limit")
        self.bytes_read += byte_count
        return value

    def write(self, value: str) -> None:
        if not self.is_open:
            raise ValueError("file resource is closed")
        if self.mode not in ("w", "a"):
            raise ValueError("file resource was not opened for writing")
        byte_count = len(value.encode("utf-8"))
        if self.bytes_written + byte_count > self.max_file_bytes:
            raise ValueError(f"write exceeds {self.max_file_bytes} byte limit")
        self.backend.write(value)
        self.bytes_written += byte_count


class _ReturnSignal(Exception):
    def __init__(self, value) -> None:
        self.value = value


class Runtime:
    def __init__(
        self,
        output=print,
        max_steps: int = DEFAULT_MAX_STEPS,
        *,
        base_path=None,
        capabilities=None,
        host=None,
        max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
        max_import_depth: int = DEFAULT_MAX_IMPORT_DEPTH,
        max_expression_depth: int = DEFAULT_MAX_EXPRESSION_DEPTH,
        max_collection_items: int = DEFAULT_MAX_COLLECTION_ITEMS,
        max_string_bytes: int = DEFAULT_MAX_STRING_BYTES,
        max_integer_bits: int = DEFAULT_MAX_INTEGER_BITS,
        max_total_collection_items: int = DEFAULT_MAX_TOTAL_COLLECTION_ITEMS,
        max_total_string_bytes: int = DEFAULT_MAX_TOTAL_STRING_BYTES,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
        max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
        max_total_source_bytes: int = DEFAULT_MAX_TOTAL_SOURCE_BYTES,
        _budget: _ExecutionBudget | None = None,
        _import_stack: tuple[object, ...] = (),
    ):
        if isinstance(max_steps, bool) or not isinstance(max_steps, int):
            raise TypeError("max_steps must be an integer")
        limits = {
            "max_steps": max_steps,
            "max_call_depth": max_call_depth,
            "max_import_depth": max_import_depth,
            "max_expression_depth": max_expression_depth,
            "max_collection_items": max_collection_items,
            "max_string_bytes": max_string_bytes,
            "max_integer_bits": max_integer_bits,
            "max_total_collection_items": max_total_collection_items,
            "max_total_string_bytes": max_total_string_bytes,
            "max_output_bytes": max_output_bytes,
            "max_source_bytes": max_source_bytes,
            "max_total_source_bytes": max_total_source_bytes,
        }
        for name, value in limits.items():
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be at least 1")

        self.variables = {}
        self.functions: dict[str, FunctionDefinitionStatement] = {}
        self.modules: dict[str, Runtime] = {}
        self.scopes = []
        self.output = output
        self.base_path = base_path
        if host is None:
            from .host import default_host

            host = default_host()
        self.host = host
        self.capabilities = (
            capabilities if capabilities is not None else host.default_capabilities()
        )
        self._import_stack = _import_stack
        self.source_path = _import_stack[-1] if _import_stack else None
        self.source_text = None
        self._budget = _budget or _ExecutionBudget(
            max_steps,
            max_call_depth,
            max_import_depth,
            max_expression_depth,
            max_collection_items,
            max_string_bytes,
            max_integer_bits,
            max_total_collection_items,
            max_total_string_bytes,
            max_output_bytes,
            max_source_bytes,
            max_total_source_bytes,
        )
        self.max_steps = self._budget.max_steps
        self.max_call_depth = self._budget.max_call_depth
        self.max_import_depth = self._budget.max_import_depth
        self.max_expression_depth = self._budget.max_expression_depth
        self.max_collection_items = self._budget.max_collection_items
        self.max_string_bytes = self._budget.max_string_bytes
        self.max_integer_bits = self._budget.max_integer_bits
        self.max_total_collection_items = self._budget.max_total_collection_items
        self.max_total_string_bytes = self._budget.max_total_string_bytes
        self.max_output_bytes = self._budget.max_output_bytes
        self.max_source_bytes = self._budget.max_source_bytes
        self.max_total_source_bytes = self._budget.max_total_source_bytes

    @property
    def steps(self) -> int:
        return self._budget.steps

    @steps.setter
    def steps(self, value: int) -> None:
        self._budget.steps = value

    @property
    def call_depth(self) -> int:
        return self._budget.call_depth

    @call_depth.setter
    def call_depth(self, value: int) -> None:
        self._budget.call_depth = value

    def prepare_source(self, source: str) -> Program:
        self.source_text = source
        try:
            source_size = len(source.encode("utf-8"))
        except UnicodeEncodeError as error:
            raise MiniRuntimeError(
                f"Source is not valid Unicode: {error}", SourceLocation(1, 1)
            ) from error
        if source_size > self.max_source_bytes:
            raise MiniRuntimeError(
                f"Source file size limit of {self.max_source_bytes} bytes exceeded",
                SourceLocation(1, 1),
            )
        self._budget.source_bytes += source_size
        if self._budget.source_bytes > self.max_total_source_bytes:
            raise MiniRuntimeError(
                f"Total source size limit of {self.max_total_source_bytes} bytes exceeded",
                SourceLocation(1, 1),
            )
        from .parser import parse_program

        try:
            return parse_program(source)
        except Exception as error:
            if (
                self.source_path
                and hasattr(error, "line")
                and not getattr(error, "filename", None)
            ):
                error.filename, error.source = self.source_path, source
            raise

    def execute_source(self, source: str) -> None:
        self.source_text = source
        try:
            self.execute(self.prepare_source(source))
        except MiniRuntimeError as error:
            error.attach_source(self.source_path, source if self.source_path else None)
            raise
        except Exception as error:
            if (
                self.source_path
                and hasattr(error, "line")
                and not getattr(error, "filename", None)
            ):
                error.filename, error.source = self.source_path, source
            raise

    def execute(self, program: Program) -> None:
        try:
            self.execute_block(program.statements)
        except RecursionError as error:
            raise MiniRuntimeError(
                "Runtime recursion limit reached", program.location
            ) from error

    def execute_block(self, statements) -> None:
        for statement in statements:
            self.steps += 1
            if self.steps > self.max_steps:
                raise MiniRuntimeError(
                    f"Execution step limit of {self.max_steps} exceeded",
                    statement.location,
                )

            if isinstance(statement, SayStatement):
                value = self.evaluate(statement.value)
                self.check_output_size(value, statement.location)
                self.output(value)

            elif isinstance(statement, ExpressionStatement):
                self.evaluate(statement.value)

            elif isinstance(statement, AssignmentStatement):
                value = self.evaluate(statement.value)
                if statement.index is None:
                    target_scope = self.scopes[-1] if self.scopes else self.variables
                    target_scope[statement.name] = value
                else:
                    collection = self.lookup_variable(
                        statement.name, statement.location
                    )
                    index = self.evaluate(statement.index)
                    try:
                        if (
                            isinstance(collection, dict)
                            and index not in collection
                            and len(collection) >= self.max_collection_items
                        ):
                            raise MiniRuntimeError(
                                f"Collection item limit of {self.max_collection_items} exceeded",
                                statement.location,
                            )
                        if isinstance(collection, dict) and index not in collection:
                            self.check_collection_size(1, statement.location)
                        collection[index] = value
                    except (IndexError, KeyError, TypeError) as error:
                        raise MiniRuntimeError(
                            f"Invalid collection assignment: {error}",
                            statement.location,
                        ) from error

            elif isinstance(statement, FunctionDefinitionStatement):
                self.validate_function_types(statement)
                self.functions[statement.name] = statement

            elif isinstance(statement, ReturnStatement):
                if self.call_depth == 0:
                    raise MiniRuntimeError(
                        "'return' can only be used inside a function",
                        statement.location,
                    )
                raise _ReturnSignal(
                    None if statement.value is None else self.evaluate(statement.value)
                )

            elif isinstance(statement, ImportStatement):
                self.import_module(statement)

            elif isinstance(statement, WithStatement):
                self.execute_with(statement)

            elif isinstance(statement, TryStatement):
                try:
                    self.execute_block(statement.body)
                except MiniRuntimeError as error:
                    target_scope = self.scopes[-1] if self.scopes else self.variables
                    target_scope[statement.error_name] = str(error)
                    self.execute_block(statement.handler)

            elif isinstance(statement, ThrowStatement):
                value = self.evaluate(statement.value)
                if not isinstance(value, (str, int, float, bool)):
                    raise MiniRuntimeError(
                        "throw requires a string, number, or boolean",
                        statement.location,
                    )
                message = str(value)
                self.check_string_size(message, statement.location)
                raise MiniRuntimeError(message, statement.location)

            elif isinstance(statement, IfStatement):
                condition = self.evaluate(statement.condition)

                if not isinstance(condition, bool):
                    raise MiniRuntimeError(
                        "If condition must be a boolean",
                        statement.location,
                    )

                if condition:
                    self.execute_block(statement.then_branch)
                elif statement.else_branch is not None:
                    self.execute_block(statement.else_branch)

            elif isinstance(statement, WhileStatement):
                while True:
                    self.steps += 1
                    if self.steps > self.max_steps:
                        raise MiniRuntimeError(
                            f"Execution step limit of {self.max_steps} exceeded",
                            statement.location,
                        )

                    condition = self.evaluate(statement.condition)

                    if not isinstance(condition, bool):
                        raise MiniRuntimeError(
                            "While condition must be a boolean",
                            statement.location,
                        )

                    if not condition:
                        break

                    self.execute_block(statement.body)

            else:
                raise MiniRuntimeError(
                    f"Unsupported statement: {type(statement).__name__}",
                    statement.location,
                )

    def check_collection_size(self, size: int, location) -> None:
        if size > self.max_collection_items:
            raise MiniRuntimeError(
                f"Collection item limit of {self.max_collection_items} exceeded",
                location,
            )
        self._budget.collection_items += size
        if self._budget.collection_items > self.max_total_collection_items:
            raise MiniRuntimeError(
                f"Total collection item limit of {self.max_total_collection_items} exceeded",
                location,
            )

    def check_string_size(self, value: str, location) -> None:
        size = len(value.encode("utf-8"))
        if size > self.max_string_bytes:
            raise MiniRuntimeError(
                f"String size limit of {self.max_string_bytes} bytes exceeded",
                location,
            )
        self._budget.string_bytes += size
        if self._budget.string_bytes > self.max_total_string_bytes:
            raise MiniRuntimeError(
                f"Total string allocation limit of {self.max_total_string_bytes} bytes exceeded",
                location,
            )

    def check_output_size(self, value, location) -> None:
        size = self.estimate_display_size(
            value, self.max_output_bytes - self._budget.output_bytes
        )
        if size > self.max_output_bytes - self._budget.output_bytes:
            raise MiniRuntimeError(
                f"Output byte limit of {self.max_output_bytes} exceeded", location
            )
        self._budget.output_bytes += size

    def estimate_display_size(self, value, remaining: int, seen=None) -> int:
        if seen is None:
            seen = set()
        if isinstance(value, str):
            return len(value.encode("utf-8"))
        if isinstance(value, (int, float, bool)) or value is None:
            return len(str(value).encode("utf-8"))
        if isinstance(value, (list, dict)):
            identity = id(value)
            if identity in seen:
                return 4
            seen.add(identity)
            total = 2
            values = value.items() if isinstance(value, dict) else enumerate(value)
            for index, item in values:
                if isinstance(value, dict):
                    total += self.estimate_display_size(index, remaining - total, seen)
                    total += 2
                total += self.estimate_display_size(item, remaining - total, seen)
                total += 1
                if total > remaining:
                    seen.remove(identity)
                    return total
            seen.remove(identity)
            return total
        return 64

    def check_number_size(self, value, location):
        if isinstance(value, int) and not isinstance(value, bool):
            if value.bit_length() > self.max_integer_bits:
                raise MiniRuntimeError(
                    f"Integer size limit of {self.max_integer_bits} bits exceeded",
                    location,
                )
        elif isinstance(value, float) and not math.isfinite(value):
            raise MiniRuntimeError("Number must be finite", location)
        return value

    def execute_with(self, statement: WithStatement) -> None:
        resource = self.evaluate(statement.resource)
        if not isinstance(resource, _FileResource):
            raise MiniRuntimeError(
                "'with' requires a file resource returned by open()",
                statement.location,
            )
        try:
            resource.open()
        except (OSError, ValueError) as error:
            raise MiniRuntimeError(str(error), statement.location) from error
        self.scopes.append({statement.name: resource})
        try:
            self.execute_block(statement.body)
        finally:
            self.scopes.pop()
            try:
                resource.close()
            except OSError as error:
                raise MiniRuntimeError(str(error), statement.location) from error

    def lookup_variable(self, name: str, location):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name in self.variables:
            return self.variables[name]
        raise MiniRuntimeError(f"Undefined variable '{name}'", location)

    def import_module(self, statement: ImportStatement) -> None:
        if self.base_path is None:
            raise MiniRuntimeError(
                "Imports require running from a file or setting module_path",
                statement.location,
            )
        if len(self._import_stack) >= self.max_import_depth:
            raise MiniRuntimeError(
                f"Module import depth limit of {self.max_import_depth} exceeded",
                statement.location,
            )
        try:
            module_path, source, module_base = self.host.load_module(
                statement.path,
                self.base_path,
                self.capabilities,
                self.capabilities.max_file_bytes,
            )
        except Exception as error:
            raise MiniRuntimeError(
                f"Cannot import '{statement.path}': {error}", statement.location
            ) from error
        if module_path in self._import_stack:
            raise MiniRuntimeError(
                f"Circular import of '{statement.path}'", statement.location
            )

        module = Runtime(
            output=self.output,
            max_steps=self.max_steps,
            base_path=module_base,
            capabilities=self.capabilities,
            host=self.host,
            _budget=self._budget,
            _import_stack=(*self._import_stack, module_path),
        )
        self.modules[statement.alias] = module
        try:
            module.execute_source(source)
        except Exception:
            self.modules.pop(statement.alias, None)
            raise

    def evaluate(self, expression):
        self._budget.expression_depth += 1
        if self._budget.expression_depth > self.max_expression_depth:
            self._budget.expression_depth -= 1
            raise MiniRuntimeError(
                f"Expression depth limit of {self.max_expression_depth} exceeded",
                expression.location,
            )
        try:
            return self._evaluate(expression)
        finally:
            self._budget.expression_depth -= 1

    def _evaluate(self, expression):
        if isinstance(expression, NumberLiteral):
            return self.check_number_size(expression.value, expression.location)

        if isinstance(expression, StringLiteral):
            self.check_string_size(expression.value, expression.location)
            return expression.value

        if isinstance(expression, BooleanLiteral):
            return expression.value

        if isinstance(expression, NullLiteral):
            return None

        if isinstance(expression, (AwaitExpression, SpawnExpression)):
            raise MiniRuntimeError(
                "Async expressions require run_async()", expression.location
            )

        if isinstance(expression, NameExpression):
            return self.lookup_variable(expression.name, expression.location)

        if isinstance(expression, CallExpression):
            return self.call_function(expression)

        if isinstance(expression, ListExpression):
            self.check_collection_size(len(expression.elements), expression.location)
            return [self.evaluate(value) for value in expression.elements]

        if isinstance(expression, MapExpression):
            self.check_collection_size(len(expression.entries), expression.location)
            result = {}
            for key_expression, value_expression in expression.entries:
                key = self.evaluate(key_expression)
                try:
                    result[key] = self.evaluate(value_expression)
                except TypeError as error:
                    raise MiniRuntimeError(
                        "Map keys must be hashable",
                        key_expression.location,
                    ) from error
            return result

        if isinstance(expression, IndexExpression):
            collection = self.evaluate(expression.collection)
            index = self.evaluate(expression.index)
            try:
                return collection[index]
            except (IndexError, KeyError, TypeError) as error:
                raise MiniRuntimeError(
                    f"Invalid collection index: {error}", expression.location
                ) from error

        if isinstance(expression, UnaryExpression):
            value = self.evaluate(expression.operand)

            if expression.operator == UnaryOperator.NEGATE:
                if not self.is_number(value):
                    raise MiniRuntimeError(
                        "Unary minus requires a number",
                        expression.location,
                    )
                return -value

            if expression.operator == UnaryOperator.NOT:
                if not isinstance(value, bool):
                    raise MiniRuntimeError(
                        "'not' requires a boolean",
                        expression.location,
                    )
                return not value

        if isinstance(expression, BinaryExpression):
            return self.evaluate_binary(expression)

        raise MiniRuntimeError(
            f"Unsupported expression: {type(expression).__name__}",
            expression.location,
        )

    def call_builtin(self, expression: CallExpression):
        arguments = [self.evaluate(argument) for argument in expression.arguments]
        return self.call_builtin_values(expression, arguments)

    def builtin(self, name: str, arguments, location):
        """Dispatch a builtin call by name, used by AOT-compiled code."""
        from .ast_nodes import CallExpression
        expression = CallExpression(location, name, tuple())
        return self.call_builtin_values(expression, arguments)

    def call_builtin_values(self, expression: CallExpression, arguments):
        if expression.name in ("sleep", "emit", "receive"):
            raise MiniRuntimeError(
                f"'{expression.name}' requires run_async()", expression.location
            )

        if expression.name == "json_encode":
            if len(arguments) != 1:
                raise MiniRuntimeError(
                    "json_encode(value) expects one argument", expression.location
                )
            self.validate_json_value(arguments[0], expression.location)
            try:
                value = json.dumps(
                    arguments[0],
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                )
            except (TypeError, ValueError, RecursionError) as error:
                raise MiniRuntimeError(
                    f"Cannot encode JSON: {error}", expression.location
                ) from error
            self.check_string_size(value, expression.location)
            return value

        if expression.name == "http_get":
            return self.http_request(expression, arguments, "GET")
        if expression.name == "http_post":
            return self.http_request(expression, arguments, "POST")

        if expression.name.startswith("gui_"):
            return self.call_gui_builtin(expression, arguments)

        if expression.name in (
            "to_string",
            "parse_int",
            "parse_float",
            "utc_now",
            "env",
        ):
            return self.call_application_utility(expression, arguments)

        if expression.name in {
            "length",
            "lower",
            "upper",
            "trim",
            "split",
            "join",
            "replace",
            "starts_with",
            "ends_with",
            "contains",
            "get",
            "has_key",
            "merge",
            "append",
            "extend",
            "remove",
            "sort",
            "reverse",
            "keys",
            "values",
            "range",
            "unique",
            "slice",
        }:
            return self.call_text_collection_builtin(expression, arguments)

        if expression.name == "json_decode":
            if len(arguments) != 1 or not isinstance(arguments[0], str):
                raise MiniRuntimeError(
                    "json_decode(text) expects a string", expression.location
                )
            self.check_string_size(arguments[0], expression.location)
            try:
                value = json.loads(arguments[0])
                self.validate_json_value(value, expression.location, reserve=True)
            except (TypeError, ValueError, RecursionError) as error:
                if isinstance(error, MiniRuntimeError):
                    raise
                raise MiniRuntimeError(
                    f"Cannot decode JSON: {error}", expression.location
                ) from error
            return value

        if expression.name == "open":
            if len(arguments) != 2 or not all(
                isinstance(value, str) for value in arguments
            ):
                raise MiniRuntimeError(
                    "open(path, mode) requires two strings", expression.location
                )
            path, mode = arguments
            if mode not in ("r", "w", "a"):
                raise MiniRuntimeError(
                    "File mode must be 'r', 'w', or 'a'", expression.location
                )
            try:
                backend = self.host.open_text_file(
                    path, mode, self.base_path, self.capabilities
                )
            except Exception as error:
                raise MiniRuntimeError(str(error), expression.location) from error
            return _FileResource(backend, mode, self.capabilities.max_file_bytes)

        if expression.name == "read":
            if len(arguments) != 1 or not isinstance(arguments[0], _FileResource):
                raise MiniRuntimeError(
                    "read(file) requires an open file resource", expression.location
                )
            try:
                value = arguments[0].read()
                self.check_string_size(value, expression.location)
                return value
            except (OSError, ValueError) as error:
                raise MiniRuntimeError(str(error), expression.location) from error

        if (
            len(arguments) != 2
            or not isinstance(arguments[0], _FileResource)
            or not isinstance(arguments[1], str)
        ):
            raise MiniRuntimeError(
                "write(file, text) requires a file and a string", expression.location
            )
        try:
            arguments[0].write(arguments[1])
        except (OSError, ValueError) as error:
            raise MiniRuntimeError(str(error), expression.location) from error
        return None

    def call_gui_builtin(self, expression, arguments):
        name = expression.name
        location = expression.location
        if not getattr(self.capabilities, "allow_gui", False):
            raise MiniRuntimeError(
                "GUI access is not permitted by the host", location
            )

        def arity(count):
            if len(arguments) != count:
                raise MiniRuntimeError(
                    f"{name} expects {count} argument(s)", location
                )

        def handle(value, label):
            if type(value) is not int or value < 1:
                raise MiniRuntimeError(
                    f"{label} must be a positive GUI handle", location
                )

        def text(value, label):
            if not isinstance(value, str):
                raise MiniRuntimeError(f"{label} must be a string", location)
            self.check_string_size(value, location)

        try:
            if name == "gui_window":
                arity(3)
                title, width, height = arguments
                text(title, "window title")
                if (
                    type(width) is not int
                    or type(height) is not int
                    or not 1 <= width <= 8192
                    or not 1 <= height <= 8192
                    or width * height > 16_777_216
                ):
                    raise MiniRuntimeError(
                        "gui_window dimensions must be from 1 to 8192 with at most 16,777,216 pixels",
                        location,
                    )
                result = self.host.gui_create_window(
                    title, width, height, self.capabilities
                )
                handle(result, "window handle")
                return result

            if name == "gui_widget":
                arity(2)
                window, spec = arguments
                handle(window, "window")
                if not isinstance(spec, dict):
                    raise MiniRuntimeError("gui_widget expects a widget map", location)
                self.validate_json_value(spec, location)
                if (
                    spec.get("kind") not in (
                        # Core themed ttk widgets
                        "label", "button", "input", "checkbox", "frame", "notebook",
                        "combobox", "scale", "progress", "text", "listbox", "tree",
                        "separator", "menu", "canvas", "scrollbar", "spinbox", "labelframe",
                        # Additional ttk widgets
                        "radio", "radiobutton", "panedwindow", "sizegrip",
                        "menubutton", "labeledscale",
                        # Classic tk widgets
                        "message", "optionmenu", "toplevel",
                        "tk_panedwindow", "tk_scale", "tk_spinbox",
                        "tk_button", "tk_label", "tk_frame", "tk_labelframe",
                        "tk_entry", "tk_checkbutton", "tk_radiobutton",
                    )
                    or type(spec.get("id")) is not int
                    or spec["id"] < 0
                    or not isinstance(spec.get("text"), str)
                    or not isinstance(spec.get("event", ""), str)
                    or type(spec.get("checked", False)) is not bool
                ):
                    raise MiniRuntimeError("Invalid GUI widget specification", location)
                self.host.gui_widget(window, spec, self.capabilities)
                return None

            if name == "gui_action":
                arity(3)
                window, action, options = arguments
                handle(window, "window")
                text(action, "GUI action")
                if not isinstance(options, dict):
                    raise MiniRuntimeError("GUI action options must be a map", location)
                self.validate_json_value(options, location)
                result = self.host.gui_action(window, action, options, self.capabilities)
                self.validate_json_value(result, location, reserve=True)
                return result

            if name == "gui_text":
                arity(2)
                window, widget = arguments
                handle(window, "window")
                if type(widget) is not int or widget < 0:
                    raise MiniRuntimeError("Widget id must be a nonnegative integer", location)
                result = self.host.gui_text(window, widget, self.capabilities)
                text(result, "widget text")
                return result

            if name == "gui_render":
                arity(2)
                window, commands = arguments
                handle(window, "window")
                if not isinstance(commands, list):
                    raise MiniRuntimeError(
                        "gui_render(window, commands) expects a list of drawing maps",
                        location,
                    )
                self.validate_json_value(commands, location)
                for command in commands:
                    if not isinstance(command, dict):
                        raise MiniRuntimeError(
                            "GUI drawing commands must be maps", location
                        )
                    operation = command.get("op")
                    color = command.get("color")
                    if (
                        operation not in ("clear", "rect", "round_rect", "text")
                        or type(color) is not int
                        or not 0 <= color <= 0xFFFFFF
                    ):
                        raise MiniRuntimeError(
                            "GUI commands need op clear/rect/text and a 24-bit color",
                            location,
                        )
                    if operation == "clear":
                        continue
                    if any(
                        type(command.get(field)) is not int
                        for field in ("x", "y")
                    ):
                        raise MiniRuntimeError(
                            "GUI drawing commands need integer x and y coordinates",
                            location,
                        )
                    if operation in ("rect", "round_rect"):
                        if any(
                            type(command.get(field)) is not int
                            or command[field] < 1
                            for field in ("width", "height")
                        ):
                            raise MiniRuntimeError(
                                "GUI rectangles need positive integer dimensions",
                                location,
                            )
                        if operation == "round_rect" and (
                            type(command.get("radius", 8)) is not int
                            or command.get("radius", 8) < 0
                        ):
                            raise MiniRuntimeError(
                                "Rounded rectangles need a non-negative integer radius",
                                location,
                            )
                    elif not isinstance(command.get("text"), str):
                        raise MiniRuntimeError(
                            "GUI text commands need a string 'text'", location
                        )
                    if operation == "text" and (
                        type(command.get("font_size", 16)) is not int
                        or not 6 <= command.get("font_size", 16) <= 96
                        or type(command.get("bold", False)) is not bool
                    ):
                        raise MiniRuntimeError(
                            "GUI text font_size must be 6..96 and bold must be boolean",
                            location,
                        )
                self.host.gui_render(window, commands, self.capabilities)
                return None

            if name == "gui_next_event":
                arity(1)
                handle(arguments[0], "window")
                result = self.host.gui_next_event(arguments[0], self.capabilities)
                if not isinstance(result, dict) or not isinstance(
                    result.get("type"), str
                ):
                    raise MiniRuntimeError(
                        "GUI host events must be maps with a string 'type'",
                        location,
                    )
                event_type = result["type"]
                if event_type not in ("close", "pointer", "key", "other", "widget", "timer"):
                    raise MiniRuntimeError(
                        f"Unsupported GUI event type '{event_type}'", location
                    )
                if event_type in ("widget", "timer") and (
                    type(result.get("id")) is not int
                    or result["id"] < 0
                    or ("checked" in result and type(result["checked"]) is not bool)
                ):
                    raise MiniRuntimeError("Invalid GUI widget event", location)
                if event_type == "pointer" and any(
                    type(result.get(field)) is not int for field in ("x", "y")
                ):
                    raise MiniRuntimeError(
                        "Pointer events must include integer 'x' and 'y' fields",
                        location,
                    )
                if event_type == "key" and (
                    not isinstance(result.get("key"), str)
                    or not isinstance(result.get("text"), str)
                ):
                    raise MiniRuntimeError(
                        "Key events must include string 'key' and 'text' fields",
                        location,
                    )
                self.validate_json_value(result, location, reserve=True)
                return result

            if name == "gui_close":
                arity(1)
                handle(arguments[0], "window")
                self.host.gui_close(arguments[0], self.capabilities)
                return None

            raise MiniRuntimeError(f"Unknown GUI operation '{name}'", location)
        except MiniRuntimeError:
            raise
        except Exception as error:
            raise MiniRuntimeError(str(error), location) from error

    def call_application_utility(self, expression, arguments):
        name = expression.name
        if name == "utc_now":
            if arguments:
                raise MiniRuntimeError(
                    "utc_now() expects no arguments", expression.location
                )
            value = self.host.utc_now()
            self.check_string_size(value, expression.location)
            return value
        if name == "env":
            if len(arguments) not in (1, 2) or not isinstance(arguments[0], str):
                raise MiniRuntimeError(
                    "env(name, default) expects a name and optional string default",
                    expression.location,
                )
            variable_name = arguments[0]
            if not self.capabilities.allows_environment_name(variable_name):
                raise MiniRuntimeError(
                    f"environment access is not permitted for '{variable_name}'",
                    expression.location,
                )
            if len(arguments) == 2 and not isinstance(arguments[1], str):
                raise MiniRuntimeError(
                    "env default must be a string", expression.location
                )
            value = self.host.get_environment(
                variable_name, arguments[1] if len(arguments) == 2 else ""
            )
            self.check_string_size(value, expression.location)
            return value
        if name == "to_string":
            if len(arguments) != 1:
                raise MiniRuntimeError(
                    "to_string(value) expects one argument", expression.location
                )
            try:
                value = str(arguments[0])
            except (RecursionError, ValueError) as error:
                raise MiniRuntimeError(
                    f"Cannot convert value to string: {error}", expression.location
                ) from error
            self.check_string_size(value, expression.location)
            return value
        if len(arguments) != 1 or not isinstance(arguments[0], str):
            raise MiniRuntimeError(
                f"{name}(text) expects one string", expression.location
            )
        text = arguments[0].strip()
        if len(text) > 4096:
            raise MiniRuntimeError(
                "Number text exceeds the 4096 character conversion limit",
                expression.location,
            )
        try:
            value = int(text, 10) if name == "parse_int" else float(text)
        except ValueError as error:
            raise MiniRuntimeError(
                f"Cannot parse {name.removeprefix('parse_')}: {error}",
                expression.location,
            ) from error
        return self.check_number_size(value, expression.location)

    def call_text_collection_builtin(self, expression, arguments):
        name = expression.name
        location = expression.location

        def arity(minimum, maximum=None):
            maximum = minimum if maximum is None else maximum
            if not minimum <= len(arguments) <= maximum:
                expected = (
                    str(minimum) if minimum == maximum else f"{minimum} or {maximum}"
                )
                raise MiniRuntimeError(
                    f"{name} expects {expected} argument(s)", location
                )

        if name == "slice":
            arity(3)
            value, start, end = arguments
            if not isinstance(value, (str, list)) or type(start) is not int or type(end) is not int:
                raise MiniRuntimeError("slice expects a string or list and two integers", location)
            result = value[start:end]
            if isinstance(result, str):
                self.check_string_size(result, location)
            else:
                self.check_collection_size(len(result), location)
            return result

        if name == "range":
            arity(1, 3)
            if any(type(value) is not int for value in arguments):
                raise MiniRuntimeError("range arguments must be integers", location)
            values = [0, *arguments] if len(arguments) == 1 else arguments.copy()
            if len(arguments) == 1:
                start, stop, step = 0, arguments[0], 1
            elif len(values) == 2:
                start, stop, step = values[0], values[1], 1
            else:
                start, stop, step = values
            if step == 0:
                raise MiniRuntimeError("range step cannot be zero", location)
            try:
                count = len(range(start, stop, step))
            except OverflowError as error:
                raise MiniRuntimeError(
                    "range exceeds the collection item limit", location
                ) from error
            self.check_collection_size(count, location)
            return [
                self.check_number_size(value, location)
                for value in range(start, stop, step)
            ]

        if name == "length":
            arity(1)
            if not isinstance(arguments[0], (str, list, dict)):
                raise MiniRuntimeError(
                    "length(value) expects a string, list, or map", location
                )
            return len(arguments[0])

        if name in ("lower", "upper", "trim"):
            arity(1)
            if not isinstance(arguments[0], str):
                raise MiniRuntimeError(f"{name}(text) expects a string", location)
            value = (
                arguments[0].lower()
                if name == "lower"
                else arguments[0].upper()
                if name == "upper"
                else arguments[0].strip()
            )
            self.check_string_size(value, location)
            return value

        if name == "split":
            arity(1, 2)
            if not isinstance(arguments[0], str) or (
                len(arguments) == 2 and not isinstance(arguments[1], str)
            ):
                raise MiniRuntimeError(
                    "split(text, separator) expects strings", location
                )
            try:
                result = (
                    arguments[0].split(None, self.max_collection_items)
                    if len(arguments) == 1
                    else arguments[0].split(arguments[1], self.max_collection_items)
                )
            except ValueError as error:
                raise MiniRuntimeError(str(error), location) from error
            if len(result) > self.max_collection_items:
                raise MiniRuntimeError("Collection item limit exceeded", location)
            self.check_collection_size(len(result), location)
            for part in result:
                self.check_string_size(part, location)
            return result

        if name == "join":
            arity(2)
            values, separator = arguments
            if (
                not isinstance(values, list)
                or not isinstance(separator, str)
                or any(not isinstance(value, str) for value in values)
            ):
                raise MiniRuntimeError(
                    "join(strings, separator) expects a list of strings and a separator",
                    location,
                )
            result = separator.join(values)
            self.check_string_size(result, location)
            return result

        if name == "replace":
            arity(3, 4)
            text, old, new = arguments[:3]
            if not all(isinstance(value, str) for value in (text, old, new)):
                raise MiniRuntimeError(
                    "replace(text, old, new) expects strings", location
                )
            count = -1
            if len(arguments) == 4:
                if type(arguments[3]) is not int or arguments[3] < 0:
                    raise MiniRuntimeError(
                        "replace count must be a nonnegative integer", location
                    )
                count = arguments[3]
            occurrences = len(text) + 1 if old == "" else text.count(old)
            if count >= 0:
                occurrences = min(occurrences, count)
            result_size = len(text.encode("utf-8")) + occurrences * (
                len(new.encode("utf-8")) - len(old.encode("utf-8"))
            )
            if result_size > self.max_string_bytes:
                raise MiniRuntimeError(
                    f"String size limit of {self.max_string_bytes} bytes exceeded",
                    location,
                )
            result = text.replace(old, new, count)
            self.check_string_size(result, location)
            return result

        if name in ("starts_with", "ends_with"):
            arity(2)
            if not all(isinstance(value, str) for value in arguments):
                raise MiniRuntimeError(
                    f"{name}(text, prefix) expects strings", location
                )
            return (
                arguments[0].startswith(arguments[1])
                if name == "starts_with"
                else arguments[0].endswith(arguments[1])
            )

        if name == "contains":
            arity(2)
            container, item = arguments
            if not isinstance(container, (str, list, dict)):
                raise MiniRuntimeError(
                    "contains(container, value) expects a string, list, or map",
                    location,
                )
            try:
                return item in container
            except TypeError as error:
                raise MiniRuntimeError(
                    "contains value must be compatible with the container", location
                ) from error

        if name == "get":
            arity(2, 3)
            mapping, key = arguments[:2]
            if not isinstance(mapping, dict):
                raise MiniRuntimeError("get(map, key, default) expects a map", location)
            try:
                return mapping.get(key, arguments[2] if len(arguments) == 3 else None)
            except TypeError as error:
                raise MiniRuntimeError("Map key must be hashable", location) from error

        if name == "has_key":
            arity(2)
            if not isinstance(arguments[0], dict):
                raise MiniRuntimeError("has_key(map, key) expects a map", location)
            try:
                return arguments[1] in arguments[0]
            except TypeError as error:
                raise MiniRuntimeError("Map key must be hashable", location) from error

        if name == "merge":
            arity(2)
            left, right = arguments
            if not isinstance(left, dict) or not isinstance(right, dict):
                raise MiniRuntimeError("merge(map, map) expects two maps", location)
            try:
                result_size = len(left) + sum(key not in left for key in right)
            except TypeError as error:
                raise MiniRuntimeError("Map key must be hashable", location) from error
            self.check_collection_size(result_size, location)
            return {**left, **right}

        if name in ("append", "extend"):
            arity(2)
            values, addition = arguments
            if not isinstance(values, list) or (
                name == "extend" and not isinstance(addition, list)
            ):
                raise MiniRuntimeError(
                    f"{name} expects a list as its first argument", location
                )
            result_size = len(values) + (1 if name == "append" else len(addition))
            self.check_collection_size(result_size, location)
            result = values + ([addition] if name == "append" else addition)
            return result

        if name == "remove":
            arity(2)
            collection, selector = arguments
            if isinstance(collection, list):
                if type(selector) is not int:
                    raise MiniRuntimeError(
                        "remove(list, index) expects an integer index", location
                    )
                try:
                    result = collection.copy()
                    del result[selector]
                except IndexError as error:
                    raise MiniRuntimeError(
                        "remove index is out of range", location
                    ) from error
                self.check_collection_size(len(result), location)
                return result
            if isinstance(collection, dict):
                try:
                    result_size = len(collection) - (selector in collection)
                    self.check_collection_size(result_size, location)
                    result = collection.copy()
                    result.pop(selector, None)
                    return result
                except TypeError as error:
                    raise MiniRuntimeError(
                        "Map key must be hashable", location
                    ) from error
            raise MiniRuntimeError("remove expects a list or map", location)

        if name in ("sort", "reverse", "unique"):
            arity(1)
            values = arguments[0]
            if not isinstance(values, list):
                raise MiniRuntimeError(f"{name}(list) expects a list", location)
            if name == "sort":
                all_numbers = all(self.is_number(value) for value in values)
                all_strings = all(isinstance(value, str) for value in values)
                if values and not (all_numbers or all_strings):
                    raise MiniRuntimeError(
                        "sort requires a list of one comparable type", location
                    )
                result = sorted(values)
            elif name == "reverse":
                result = list(reversed(values))
            else:
                if any(
                    not isinstance(value, (str, int, float, bool, type(None)))
                    for value in values
                ):
                    raise MiniRuntimeError(
                        "unique supports only scalar values", location
                    )
                result = []
                seen = set()
                for value in values:
                    if value not in seen:
                        seen.add(value)
                        result.append(value)
            self.check_collection_size(len(result), location)
            return result

        if name in ("keys", "values"):
            arity(1)
            if not isinstance(arguments[0], dict):
                raise MiniRuntimeError(f"{name}(map) expects a map", location)
            result = list(
                arguments[0].keys() if name == "keys" else arguments[0].values()
            )
            self.check_collection_size(len(result), location)
            return result

    def http_request(self, expression, arguments, method):
        expected = 1 if method == "GET" else 2
        if (
            len(arguments) != expected
            or not isinstance(arguments[0], str)
            or (method == "POST" and not isinstance(arguments[1], str))
        ):
            raise MiniRuntimeError(
                f"http_{method.lower()} expects "
                + ("a URL" if method == "GET" else "a URL and text body"),
                expression.location,
            )
        url = arguments[0]
        try:
            result = self.host.http_request(
                url,
                method,
                None if method == "GET" else arguments[1],
                self.capabilities,
            )
        except Exception as error:
            raise MiniRuntimeError(
                f"HTTP request failed: {error}", expression.location
            ) from error
        self.check_string_size(result, expression.location)
        return result

    def validate_json_value(
        self, value, location, *, reserve: bool = False, seen=None, depth: int = 0
    ) -> None:
        if seen is None:
            seen = set()
        if depth > self.max_expression_depth:
            raise MiniRuntimeError("JSON nesting depth limit exceeded", location)
        if value is None or isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            self.check_number_size(value, location)
            return
        if isinstance(value, str):
            if reserve:
                self.check_string_size(value, location)
            elif len(value.encode("utf-8")) > self.max_string_bytes:
                raise MiniRuntimeError(
                    f"String size limit of {self.max_string_bytes} bytes exceeded",
                    location,
                )
            return
        if isinstance(value, (list, dict)):
            identity = id(value)
            if identity in seen:
                raise MiniRuntimeError("JSON values cannot contain cycles", location)
            seen.add(identity)
            if len(value) > self.max_collection_items:
                raise MiniRuntimeError(
                    f"Collection item limit of {self.max_collection_items} exceeded",
                    location,
                )
            if reserve:
                self.check_collection_size(len(value), location)
            if isinstance(value, list):
                for item in value:
                    self.validate_json_value(
                        item, location, reserve=reserve, seen=seen, depth=depth + 1
                    )
            else:
                for key, item in value.items():
                    if not isinstance(key, str):
                        raise MiniRuntimeError(
                            "JSON map keys must be strings", location
                        )
                    self.validate_json_value(
                        key, location, reserve=reserve, seen=seen, depth=depth + 1
                    )
                    self.validate_json_value(
                        item, location, reserve=reserve, seen=seen, depth=depth + 1
                    )
            seen.remove(identity)
            return
        raise MiniRuntimeError(
            f"Unsupported JSON value: {type(value).__name__}", location
        )

    def validate_function_types(self, function: FunctionDefinitionStatement) -> None:
        for parameter in function.parameters:
            if parameter.type_annotation is not None:
                self.validate_type_reference(
                    parameter.type_annotation,
                    function.type_parameters,
                    function.location,
                )
        if function.return_type is not None:
            self.validate_type_reference(
                function.return_type,
                function.type_parameters,
                function.location,
            )

    def validate_type_reference(self, type_ref, type_parameters, location) -> None:
        if type_ref.name in type_parameters:
            valid = not type_ref.arguments
        else:
            name = type_ref.name.lower()
            if name in ("list", "array"):
                valid = len(type_ref.arguments) <= 1
            elif name in ("map", "dictionary"):
                valid = len(type_ref.arguments) in (0, 2)
            elif name == "task":
                valid = len(type_ref.arguments) == 1
            else:
                valid = (
                    name
                    in {
                        "any",
                        "object",
                        "number",
                        "int",
                        "integer",
                        "float",
                        "string",
                        "text",
                        "boolean",
                        "bool",
                        "void",
                    }
                    and not type_ref.arguments
                )
        if not valid:
            raise MiniRuntimeError(
                f"Invalid type annotation '{self.format_type(type_ref)}'",
                location,
            )
        for argument in type_ref.arguments:
            self.validate_type_reference(argument, type_parameters, location)

    def call_function(self, expression: CallExpression):
        if (
            expression.module_name is None
            and expression.name in STANDARD_LIBRARY_BUILTINS
        ):
            return self.call_builtin(expression)
        target = self
        if expression.module_name is not None:
            target = self.modules.get(expression.module_name)
            if target is None:
                raise MiniRuntimeError(
                    f"Unknown module '{expression.module_name}'", expression.location
                )
        function = target.functions.get(expression.name)
        if function is None:
            raise MiniRuntimeError(
                f"Undefined function '{expression.name}'", expression.location
            )

        if function.is_async:
            raise MiniRuntimeError(
                f"Async function '{function.name}' requires run_async()",
                expression.location,
            )
        arguments = [self.evaluate(argument) for argument in expression.arguments]
        return self.call_function_values(target, function, expression, arguments)

    def call_function_values(self, target, function, expression, arguments):
        if len(arguments) != len(function.parameters):
            raise MiniRuntimeError(
                f"Function '{function.name}' expects {len(function.parameters)} arguments, "
                f"got {len(arguments)}",
                expression.location,
            )

        bindings = {}
        for parameter, value in zip(function.parameters, arguments, strict=True):
            if parameter.type_annotation is not None and not self.matches_type(
                value, parameter.type_annotation, function.type_parameters, bindings
            ):
                raise MiniRuntimeError(
                    f"Argument '{parameter.name}' must have type "
                    f"{self.format_type(parameter.type_annotation)}",
                    expression.location,
                )

        if target.call_depth >= self.max_call_depth:
            raise MiniRuntimeError(
                f"Function call depth limit of {self.max_call_depth} exceeded",
                expression.location,
            )
        local_scope = {
            parameter.name: value
            for parameter, value in zip(function.parameters, arguments, strict=True)
        }
        previous_scopes = target.scopes
        target.scopes = [local_scope]
        target.call_depth += 1
        try:
            try:
                target.execute_block(function.body)
            except _ReturnSignal as signal:
                result = signal.value
            else:
                result = None
        except MiniRuntimeError as error:
            error.attach_source(target.source_path, target.source_text if target.source_path else None)
            error.add_frame(function.name, expression.location, self.source_path)
            raise
        finally:
            target.scopes = previous_scopes
            target.call_depth -= 1

        if function.return_type is not None and not target.matches_type(
            result, function.return_type, function.type_parameters, bindings
        ):
            raise MiniRuntimeError(
                f"Function '{function.name}' must return "
                f"{target.format_type(function.return_type)}",
                function.location,
            )
        return result

    def matches_type(
        self, value, expected, type_parameters, bindings, seen=None
    ) -> bool:
        if seen is None:
            seen = set()
        pair = (id(value), id(expected))
        if pair in seen:
            return True
        seen.add(pair)
        if expected.name in type_parameters:
            actual = self.infer_type(value)
            existing = bindings.get(expected.name)
            if existing is None:
                bindings[expected.name] = actual
                return True
            return existing == actual

        name = expected.name.lower()
        if name in ("any", "object"):
            return True
        if name == "number":
            return self.is_number(value)
        if name in ("int", "integer"):
            return type(value) is int
        if name == "float":
            return type(value) is float
        if name in ("string", "text"):
            return isinstance(value, str)
        if name in ("boolean", "bool"):
            return isinstance(value, bool)
        if name == "void":
            return value is None
        if name in ("list", "array"):
            return (
                isinstance(value, list)
                and len(expected.arguments) <= 1
                and (
                    not expected.arguments
                    or all(
                        self.matches_type(
                            item, expected.arguments[0], type_parameters, bindings, seen
                        )
                        for item in value
                    )
                )
            )
        if name in ("map", "dictionary"):
            return (
                isinstance(value, dict)
                and len(expected.arguments) in (0, 2)
                and (
                    not expected.arguments
                    or all(
                        self.matches_type(
                            key, expected.arguments[0], type_parameters, bindings, seen
                        )
                        and self.matches_type(
                            item, expected.arguments[1], type_parameters, bindings, seen
                        )
                        for key, item in value.items()
                    )
                )
            )
        return False

    def infer_type(self, value, seen=None) -> TypeReference:
        if seen is None:
            seen = set()
        if isinstance(value, bool):
            return TypeReference("Boolean")
        if self.is_number(value):
            return TypeReference("Number")
        if isinstance(value, str):
            return TypeReference("String")
        if isinstance(value, list):
            if id(value) in seen or not value:
                return TypeReference("List", (TypeReference("Any"),))
            seen.add(id(value))
            return TypeReference("List", (self.infer_type(value[0], seen),))
        if isinstance(value, dict):
            if id(value) in seen or not value:
                return TypeReference(
                    "Map", (TypeReference("Any"), TypeReference("Any"))
                )
            seen.add(id(value))
            key, item = next(iter(value.items()))
            return TypeReference(
                "Map", (self.infer_type(key, seen), self.infer_type(item, seen))
            )
        return TypeReference("Void")

    @staticmethod
    def format_type(type_reference) -> str:
        if not type_reference.arguments:
            return type_reference.name
        arguments = ", ".join(
            Runtime.format_type(argument) for argument in type_reference.arguments
        )
        return f"{type_reference.name}<{arguments}>"

    def evaluate_binary(self, expression: BinaryExpression):
        operator = expression.operator
        left = self.evaluate(expression.left)

        if operator == BinaryOperator.AND:
            if not isinstance(left, bool):
                raise MiniRuntimeError(
                    "'and' requires booleans",
                    expression.location,
                )
            if not left:
                return False

            right = self.evaluate(expression.right)
            if not isinstance(right, bool):
                raise MiniRuntimeError(
                    "'and' requires booleans",
                    expression.location,
                )
            return right

        if operator == BinaryOperator.OR:
            if not isinstance(left, bool):
                raise MiniRuntimeError(
                    "'or' requires booleans",
                    expression.location,
                )
            if left:
                return True

            right = self.evaluate(expression.right)
            if not isinstance(right, bool):
                raise MiniRuntimeError(
                    "'or' requires booleans",
                    expression.location,
                )
            return right

        right = self.evaluate(expression.right)

        if operator == BinaryOperator.ADD:
            if self.is_number(left) and self.is_number(right):
                return self.check_number_size(left + right, expression.location)
            if isinstance(left, str) and isinstance(right, str):
                value = left + right
                self.check_string_size(value, expression.location)
                return value
            raise MiniRuntimeError(
                "'+' requires two numbers or two strings",
                expression.location,
            )

        if operator in (
            BinaryOperator.SUBTRACT,
            BinaryOperator.MULTIPLY,
            BinaryOperator.DIVIDE,
        ):
            if not self.is_number(left) or not self.is_number(right):
                raise MiniRuntimeError(
                    "Arithmetic operators require numbers",
                    expression.location,
                )

            if operator == BinaryOperator.SUBTRACT:
                return self.check_number_size(left - right, expression.location)
            if operator == BinaryOperator.MULTIPLY:
                return self.check_number_size(left * right, expression.location)
            if right == 0:
                raise MiniRuntimeError("Division by zero", expression.location)
            return self.check_number_size(left / right, expression.location)

        if operator in (
            BinaryOperator.EQUAL,
            BinaryOperator.NOT_EQUAL,
        ):
            if operator == BinaryOperator.EQUAL:
                return left == right
            return left != right

        if operator in (
            BinaryOperator.LESS,
            BinaryOperator.LESS_EQUAL,
            BinaryOperator.GREATER,
            BinaryOperator.GREATER_EQUAL,
        ):
            if type(left) is not type(right) or not (
                self.is_number(left) or isinstance(left, str)
            ):
                raise MiniRuntimeError(
                    "Comparison requires two numbers or two strings of the same type",
                    expression.location,
                )

            if operator == BinaryOperator.LESS:
                return left < right
            if operator == BinaryOperator.LESS_EQUAL:
                return left <= right
            if operator == BinaryOperator.GREATER:
                return left > right
            return left >= right

        raise MiniRuntimeError(
            f"Unsupported operator: {operator}",
            expression.location,
        )

    @staticmethod
    def is_number(value) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

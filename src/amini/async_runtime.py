"""Cooperative asyncio runtime for A Mini programs."""

from __future__ import annotations

import asyncio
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
    ReturnStatement,
    SayStatement,
    SpawnExpression,
    StringLiteral,
    ThrowStatement,
    TryStatement,
    UnaryExpression,
    UnaryOperator,
    WhileStatement,
    WithStatement,
)
from .errors import MiniRuntimeError
from .runtime import (
    STANDARD_LIBRARY_BUILTINS,
    Runtime,
    _FileResource,
    _ReturnSignal,
)


class _PendingCall:
    def __init__(self, runtime, target, function, expression, arguments):
        self.runtime = runtime
        self.target = target
        self.function = function
        self.expression = expression
        self.arguments = arguments

    async def run(self):
        return await self.runtime.call_async_function(
            self.target, self.function, self.expression, self.arguments
        )


class _PendingOperation:
    def __init__(self, operation):
        self.operation = operation

    async def run(self):
        return await self.operation()


class AsyncRuntime(Runtime):
    def __init__(
        self,
        *args,
        max_async_tasks=128,
        max_async_wait_seconds=30.0,
        _event_queues=None,
        _active_tasks=None,
        _all_tasks=None,
        _handled_tasks=None,
        _async_call_depth=0,
        **kwargs,
    ):
        if (
            isinstance(max_async_tasks, bool)
            or not isinstance(max_async_tasks, int)
            or max_async_tasks < 1
        ):
            raise ValueError("max_async_tasks must be a positive integer")
        if (
            isinstance(max_async_wait_seconds, bool)
            or not isinstance(max_async_wait_seconds, (int, float))
            or not math.isfinite(max_async_wait_seconds)
            or max_async_wait_seconds <= 0
        ):
            raise ValueError("max_async_wait_seconds must be a positive finite number")
        super().__init__(*args, **kwargs)
        self.max_async_tasks = max_async_tasks
        self.max_async_wait_seconds = float(max_async_wait_seconds)
        self.event_queues = _event_queues if _event_queues is not None else {}
        self.active_tasks = _active_tasks if _active_tasks is not None else set()
        self.all_tasks = _all_tasks if _all_tasks is not None else []
        self.handled_tasks = _handled_tasks if _handled_tasks is not None else set()
        self.async_call_depth = _async_call_depth
        self.async_expression_depth = 0

    async def execute_source_async(self, source):
        self.source_text = source
        try:
            program = self.prepare_source(source)
            await self.execute_block_async(program.statements)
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

    async def join_tasks(self):
        processed = set()
        while True:
            pending = [
                task
                for task in self.all_tasks
                if task not in processed and task not in self.handled_tasks
            ]
            if not pending:
                break
            processed.update(pending)
            results = await asyncio.gather(*pending, return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result

    def spawn(self, pending, location):
        self.active_tasks.difference_update(
            {task for task in self.active_tasks if task.done()}
        )
        if len(self.active_tasks) >= self.max_async_tasks:
            raise MiniRuntimeError(
                f"Async task limit of {self.max_async_tasks} exceeded", location
            )
        task = asyncio.create_task(pending.run())
        self.active_tasks.add(task)
        self.all_tasks.append(task)
        task.add_done_callback(self.active_tasks.discard)
        return task

    async def evaluate_async(self, expression):
        self.async_expression_depth += 1
        if self.async_expression_depth > self.max_expression_depth:
            self.async_expression_depth -= 1
            raise MiniRuntimeError(
                f"Expression depth limit of {self.max_expression_depth} exceeded",
                expression.location,
            )
        try:
            return await self._evaluate_async(expression)
        finally:
            self.async_expression_depth -= 1

    async def _evaluate_async(self, expression):
        if isinstance(
            expression,
            (NumberLiteral, StringLiteral, BooleanLiteral, NullLiteral, NameExpression),
        ):
            return self.evaluate(expression)
        if isinstance(expression, AwaitExpression):
            value = await self.evaluate_async(expression.value)
            if isinstance(value, (_PendingCall, _PendingOperation)):
                try:
                    return await asyncio.wait_for(
                        value.run(), self.max_async_wait_seconds
                    )
                except TimeoutError as error:
                    raise MiniRuntimeError(
                        "Async operation timed out", expression.location
                    ) from error
            if isinstance(value, asyncio.Task):
                try:
                    result = await asyncio.wait_for(value, self.max_async_wait_seconds)
                    return result
                except TimeoutError as error:
                    raise MiniRuntimeError(
                        "Async task timed out", expression.location
                    ) from error
                finally:
                    self.handled_tasks.add(value)
            raise MiniRuntimeError(
                "'await' requires an async call or task", expression.location
            )
        if isinstance(expression, SpawnExpression):
            pending = await self.evaluate_async(expression.call)
            if not isinstance(pending, _PendingCall):
                raise MiniRuntimeError(
                    "'spawn' requires an async function call", expression.location
                )
            return self.spawn(pending, expression.location)
        if isinstance(expression, CallExpression):
            if expression.module_name is None and expression.name.startswith("gui_"):
                raise MiniRuntimeError(
                    "GUI operations currently require the synchronous runtime",
                    expression.location,
                )
            args = [await self.evaluate_async(arg) for arg in expression.arguments]
            if expression.module_name is None and expression.name in (
                "sleep",
                "emit",
                "receive",
            ):
                return self.async_builtin(expression, args)
            if (
                expression.module_name is None
                and expression.name in STANDARD_LIBRARY_BUILTINS
            ):
                if expression.name in ("http_get", "http_post"):
                    return _PendingOperation(
                        lambda: asyncio.to_thread(
                            self.call_builtin_values, expression, args
                        )
                    )
                return self.call_builtin_values(expression, args)
            target = (
                self
                if expression.module_name is None
                else self.modules.get(expression.module_name)
            )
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
                return _PendingCall(self, target, function, expression, args)
            return target.call_function_values(target, function, expression, args)
        if isinstance(expression, ListExpression):
            self.check_collection_size(len(expression.elements), expression.location)
            return [await self.evaluate_async(v) for v in expression.elements]
        if isinstance(expression, MapExpression):
            self.check_collection_size(len(expression.entries), expression.location)
            result = {}
            for key_expr, value_expr in expression.entries:
                key = await self.evaluate_async(key_expr)
                try:
                    result[key] = await self.evaluate_async(value_expr)
                except TypeError as error:
                    raise MiniRuntimeError(
                        "Map keys must be hashable", key_expr.location
                    ) from error
            return result
        if isinstance(expression, IndexExpression):
            collection = await self.evaluate_async(expression.collection)
            index = await self.evaluate_async(expression.index)
            try:
                return collection[index]
            except (IndexError, KeyError, TypeError) as error:
                raise MiniRuntimeError(
                    f"Invalid collection index: {error}", expression.location
                ) from error
        if isinstance(expression, UnaryExpression):
            value = await self.evaluate_async(expression.operand)
            if expression.operator == UnaryOperator.NEGATE and self.is_number(value):
                return self.check_number_size(-value, expression.location)
            if expression.operator == UnaryOperator.NOT and isinstance(value, bool):
                return not value
            raise MiniRuntimeError("Invalid unary operand", expression.location)
        if isinstance(expression, BinaryExpression):
            left = await self.evaluate_async(expression.left)
            op = expression.operator
            if op == BinaryOperator.AND:
                if not isinstance(left, bool):
                    raise MiniRuntimeError(
                        "'and' requires booleans", expression.location
                    )
                if not left:
                    return False
                right = await self.evaluate_async(expression.right)
                if not isinstance(right, bool):
                    raise MiniRuntimeError(
                        "'and' requires booleans", expression.location
                    )
                return right
            if op == BinaryOperator.OR:
                if not isinstance(left, bool):
                    raise MiniRuntimeError(
                        "'or' requires booleans", expression.location
                    )
                if left:
                    return True
                right = await self.evaluate_async(expression.right)
                if not isinstance(right, bool):
                    raise MiniRuntimeError(
                        "'or' requires booleans", expression.location
                    )
                return right
            right = await self.evaluate_async(expression.right)
            return self.binary_values(expression, left, right)
        raise MiniRuntimeError(
            f"Unsupported expression: {type(expression).__name__}", expression.location
        )

    def binary_values(self, expression, left, right):
        op = expression.operator
        if op == BinaryOperator.ADD:
            if self.is_number(left) and self.is_number(right):
                return self.check_number_size(left + right, expression.location)
            if isinstance(left, str) and isinstance(right, str):
                value = left + right
                self.check_string_size(value, expression.location)
                return value
            raise MiniRuntimeError(
                "'+' requires two numbers or two strings", expression.location
            )
        if op in (
            BinaryOperator.SUBTRACT,
            BinaryOperator.MULTIPLY,
            BinaryOperator.DIVIDE,
        ):
            if not self.is_number(left) or not self.is_number(right):
                raise MiniRuntimeError(
                    "Arithmetic operators require numbers", expression.location
                )
            if op == BinaryOperator.SUBTRACT:
                value = left - right
            elif op == BinaryOperator.MULTIPLY:
                value = left * right
            elif right == 0:
                raise MiniRuntimeError("Division by zero", expression.location)
            else:
                value = left / right
            return self.check_number_size(value, expression.location)
        if op == BinaryOperator.EQUAL:
            return left == right
        if op == BinaryOperator.NOT_EQUAL:
            return left != right
        if type(left) is not type(right) or not (
            self.is_number(left) or isinstance(left, str)
        ):
            raise MiniRuntimeError(
                "Comparison requires two numbers or two strings of the same type",
                expression.location,
            )
        return {
            BinaryOperator.LESS: lambda: left < right,
            BinaryOperator.LESS_EQUAL: lambda: left <= right,
            BinaryOperator.GREATER: lambda: left > right,
            BinaryOperator.GREATER_EQUAL: lambda: left >= right,
        }[op]()

    def async_builtin(self, expression, args):
        name = expression.name
        if name == "sleep":
            if (
                len(args) != 1
                or not self.is_number(args[0])
                or args[0] < 0
                or args[0] > self.max_async_wait_seconds
            ):
                raise MiniRuntimeError(
                    f"sleep(seconds) expects 0..{self.max_async_wait_seconds}",
                    expression.location,
                )
            return _PendingOperation(lambda: asyncio.sleep(args[0]))
        if name == "emit":
            if len(args) != 2 or not isinstance(args[0], str):
                raise MiniRuntimeError(
                    "emit(name, payload) expects a string name and payload",
                    expression.location,
                )
            self.check_string_size(args[0], expression.location)
            self.validate_json_value(args[1], expression.location)
            try:
                encoded = json.dumps(args[1], ensure_ascii=False, allow_nan=False)
                self.check_string_size(encoded, expression.location)
                snapshot = json.loads(encoded)
                self.validate_json_value(snapshot, expression.location, reserve=True)
            except (TypeError, ValueError, RecursionError) as error:
                if isinstance(error, MiniRuntimeError):
                    raise
                raise MiniRuntimeError(
                    f"Cannot emit event payload: {error}", expression.location
                ) from error
            queue = self.event_queues.setdefault(args[0], asyncio.Queue(maxsize=1000))
            if queue.full():
                raise MiniRuntimeError("Event queue is full", expression.location)
            queue.put_nowait(snapshot)
            return None
        if len(args) != 1 or not isinstance(args[0], str):
            raise MiniRuntimeError(
                "receive(name) expects a string name", expression.location
            )
        self.check_string_size(args[0], expression.location)
        queue = self.event_queues.setdefault(args[0], asyncio.Queue(maxsize=1000))

        async def receive():
            try:
                return await asyncio.wait_for(queue.get(), self.max_async_wait_seconds)
            except TimeoutError as error:
                raise MiniRuntimeError(
                    "Event receive timed out", expression.location
                ) from error

        return _PendingOperation(receive)

    def matches_type(self, value, expected, type_parameters, bindings, seen=None):
        if expected.name.lower() == "task":
            return isinstance(value, asyncio.Task) and len(expected.arguments) == 1
        return super().matches_type(value, expected, type_parameters, bindings, seen)

    def call_builtin_values(self, expression, arguments):
        if expression.name.startswith("gui_"):
            raise MiniRuntimeError(
                "GUI operations currently require the synchronous runtime",
                expression.location,
            )
        return super().call_builtin_values(expression, arguments)

    async def call_async_function(self, target, function, expression, arguments):
        bindings = {}
        if len(arguments) != len(function.parameters):
            raise MiniRuntimeError(
                f"Function '{function.name}' expects {len(function.parameters)} arguments, got {len(arguments)}",
                expression.location,
            )
        for parameter, value in zip(function.parameters, arguments, strict=True):
            if parameter.type_annotation is not None and not target.matches_type(
                value, parameter.type_annotation, function.type_parameters, bindings
            ):
                raise MiniRuntimeError(
                    f"Argument '{parameter.name}' must have type {target.format_type(parameter.type_annotation)}",
                    expression.location,
                )
        if self.async_call_depth >= self.max_call_depth:
            raise MiniRuntimeError(
                f"Function call depth limit of {self.max_call_depth} exceeded",
                expression.location,
            )
        child = AsyncRuntime(
            output=target.output,
            base_path=target.base_path,
            capabilities=target.capabilities,
            host=target.host,
            _budget=target._budget,
            _import_stack=target._import_stack,
            max_async_tasks=self.max_async_tasks,
            max_async_wait_seconds=self.max_async_wait_seconds,
            _event_queues=self.event_queues,
            _active_tasks=self.active_tasks,
            _all_tasks=self.all_tasks,
            _handled_tasks=self.handled_tasks,
            _async_call_depth=self.async_call_depth + 1,
        )
        child.variables = target.variables
        child.functions = target.functions
        child.modules = target.modules
        child.source_path = target.source_path
        child.source_text = target.source_text
        child.scopes = [
            {p.name: v for p, v in zip(function.parameters, arguments, strict=True)}
        ]
        try:
            await child.execute_block_async(function.body)
        except _ReturnSignal as signal:
            result = signal.value
        except MiniRuntimeError as error:
            error.attach_source(
                target.source_path, target.source_text if target.source_path else None
            )
            error.add_frame(function.name, expression.location, self.source_path)
            raise
        else:
            result = None
        if function.return_type is not None and not target.matches_type(
            result, function.return_type, function.type_parameters, bindings
        ):
            raise MiniRuntimeError(
                f"Function '{function.name}' must return {target.format_type(function.return_type)}",
                function.location,
            )
        return result

    async def execute_block_async(self, statements):
        for statement in statements:
            self.steps += 1
            if self.steps > self.max_steps:
                raise MiniRuntimeError(
                    f"Execution step limit of {self.max_steps} exceeded",
                    statement.location,
                )
            if isinstance(statement, SayStatement):
                value = await self.evaluate_async(statement.value)
                if isinstance(value, (_PendingCall, _PendingOperation)):
                    raise MiniRuntimeError(
                        "Async result must be awaited", statement.location
                    )
                self.check_output_size(value, statement.location)
                self.output(value)
            elif isinstance(statement, ExpressionStatement):
                value = await self.evaluate_async(statement.value)
                if isinstance(value, (_PendingCall, _PendingOperation)):
                    raise MiniRuntimeError(
                        "Async result must be awaited or spawned", statement.location
                    )
            elif isinstance(statement, AssignmentStatement):
                value = await self.evaluate_async(statement.value)
                if statement.index is None:
                    (self.scopes[-1] if self.scopes else self.variables)[
                        statement.name
                    ] = value
                else:
                    collection = self.lookup_variable(
                        statement.name, statement.location
                    )
                    index = await self.evaluate_async(statement.index)
                    try:
                        if (
                            isinstance(collection, dict)
                            and index not in collection
                            and len(collection) >= self.max_collection_items
                        ):
                            raise MiniRuntimeError(
                                "Collection item limit exceeded", statement.location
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
                if not self.scopes:
                    raise MiniRuntimeError(
                        "'return' can only be used inside a function",
                        statement.location,
                    )
                raise _ReturnSignal(
                    None
                    if statement.value is None
                    else await self.evaluate_async(statement.value)
                )
            elif isinstance(statement, ImportStatement):
                await self.import_module_async(statement)
            elif isinstance(statement, WithStatement):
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
                    await self.execute_block_async(statement.body)
                finally:
                    self.scopes.pop()
                    resource.close()
            elif isinstance(statement, TryStatement):
                try:
                    await self.execute_block_async(statement.body)
                except MiniRuntimeError as error:
                    (self.scopes[-1] if self.scopes else self.variables)[
                        statement.error_name
                    ] = str(error)
                    await self.execute_block_async(statement.handler)
            elif isinstance(statement, ThrowStatement):
                value = await self.evaluate_async(statement.value)
                if not isinstance(value, (str, int, float, bool)):
                    raise MiniRuntimeError(
                        "throw requires a string, number, or boolean",
                        statement.location,
                    )
                raise MiniRuntimeError(str(value), statement.location)
            elif isinstance(statement, IfStatement):
                condition = await self.evaluate_async(statement.condition)
                if not isinstance(condition, bool):
                    raise MiniRuntimeError(
                        "If condition must be a boolean", statement.location
                    )
                if condition:
                    await self.execute_block_async(statement.then_branch)
                elif statement.else_branch is not None:
                    await self.execute_block_async(statement.else_branch)
            elif isinstance(statement, WhileStatement):
                while True:
                    self.steps += 1
                    if self.steps > self.max_steps:
                        raise MiniRuntimeError(
                            f"Execution step limit of {self.max_steps} exceeded",
                            statement.location,
                        )
                    condition = await self.evaluate_async(statement.condition)
                    if not isinstance(condition, bool):
                        raise MiniRuntimeError(
                            "While condition must be a boolean", statement.location
                        )
                    if not condition:
                        break
                    await self.execute_block_async(statement.body)
            else:
                raise MiniRuntimeError(
                    f"Unsupported statement: {type(statement).__name__}",
                    statement.location,
                )

    async def import_module_async(self, statement):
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
            path, source, module_base = self.host.load_module(
                statement.path,
                self.base_path,
                self.capabilities,
                self.capabilities.max_file_bytes,
            )
        except Exception as error:
            raise MiniRuntimeError(
                f"Cannot import '{statement.path}': {error}", statement.location
            ) from error
        if path in self._import_stack:
            raise MiniRuntimeError(
                f"Circular import of '{statement.path}'", statement.location
            )
        module = AsyncRuntime(
            output=self.output,
            base_path=module_base,
            capabilities=self.capabilities,
            host=self.host,
            _budget=self._budget,
            _import_stack=(*self._import_stack, path),
            max_async_tasks=self.max_async_tasks,
            max_async_wait_seconds=self.max_async_wait_seconds,
            _event_queues=self.event_queues,
            _active_tasks=self.active_tasks,
            _all_tasks=self.all_tasks,
            _handled_tasks=self.handled_tasks,
        )
        self.modules[statement.alias] = module
        try:
            await module.execute_source_async(source)
        except Exception:
            self.modules.pop(statement.alias, None)
            raise

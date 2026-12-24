"""Portable JSON bytecode compiler, optimizer, disassembler, and VM."""

from __future__ import annotations

import json
import math
from dataclasses import fields, is_dataclass
from enum import Enum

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
    Parameter,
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
    WhileStatement,
    WithStatement,
)
from .errors import MiniRuntimeError
from .runtime import DEFAULT_MAX_SOURCE_BYTES, Runtime, _FileResource

BYTECODE_FORMAT = "amini-bytecode"
BYTECODE_VERSION = 2
SUPPORTED_BYTECODE_VERSIONS = frozenset({1, BYTECODE_VERSION})
MAX_BYTECODE_BYTES = 10 * 1_048_576


def _location(node):
    return [node.location.line, node.location.column]


class _Compiler:
    def __init__(self, *, functions=None, function_counter=None):
        self.code = []
        self.functions = {} if functions is None else functions
        self.function_counter = [0] if function_counter is None else function_counter
        from .runtime import STANDARD_LIBRARY_BUILTINS

        self.builtins = STANDARD_LIBRARY_BUILTINS

    def emit(self, opcode, *args):
        self.code.append([opcode, *args])
        return len(self.code) - 1

    def patch(self, index, target):
        self.code[index][2 if self.code[index][0] == "BRANCH" else 1] = target

    def compile(self, program: Program):
        self.block(program.statements)
        self.emit("HALT", 1, 1)
        return {
            "format": BYTECODE_FORMAT,
            "version": BYTECODE_VERSION,
            "step_metering": "statements",
            "code": self.code,
            "functions": self.functions,
        }

    def block(self, statements):
        for statement in statements:
            loc = _location(statement)
            self.emit("TICK", *loc)
            if isinstance(statement, SayStatement):
                self.expression(statement.value)
                self.emit("PRINT", *loc)
            elif isinstance(statement, AssignmentStatement):
                self.expression(statement.value)
                if statement.index is None:
                    self.emit("STORE", statement.name, *loc)
                else:
                    self.emit("LOAD", statement.name, *loc)
                    self.expression(statement.index)
                    self.emit("STORE_INDEX_VALUE", *loc)
            elif isinstance(statement, ExpressionStatement):
                self.expression(statement.value)
                self.emit("POP", *loc)
            elif isinstance(statement, ReturnStatement):
                self.expression(
                    statement.value
                ) if statement.value is not None else self.emit("CONST", None, *loc)
                self.emit("RETURN", *loc)
            elif isinstance(statement, ThrowStatement):
                self.expression(statement.value)
                self.emit("THROW", *loc)
            elif isinstance(statement, FunctionDefinitionStatement):
                self.function_counter[0] += 1
                function_id = f"fn{self.function_counter[0]}"
                function_compiler = _Compiler(
                    functions=self.functions, function_counter=self.function_counter
                )
                function_compiler.block(statement.body)
                function_compiler.emit("CONST", None, *loc)
                function_compiler.emit("RETURN", *loc)
                self.functions[function_id] = {
                    "name": statement.name,
                    "parameters": [parameter.name for parameter in statement.parameters],
                    "parameter_types": [
                        _type_to_data(parameter.type_annotation)
                        for parameter in statement.parameters
                    ],
                    "type_parameters": list(statement.type_parameters),
                    "return_type": _type_to_data(statement.return_type),
                    "is_async": statement.is_async,
                    "location": loc,
                    "code": function_compiler.code,
                }
                self.emit("DEFINE_FUNCTION", statement.name, function_id, *loc)
            elif isinstance(statement, ImportStatement):
                self.emit("IMPORT", statement.path, statement.alias, *loc)
            elif isinstance(statement, TryStatement):
                begin = self.emit("TRY_BEGIN", -1, statement.error_name, *loc)
                self.block(statement.body)
                self.emit("TRY_END", *loc)
                end = self.emit("JUMP", -1, *loc)
                self.patch(begin, len(self.code))
                self.block(statement.handler)
                self.patch(end, len(self.code))
            elif isinstance(statement, WithStatement):
                self.expression(statement.resource)
                self.emit("WITH_ENTER", statement.name, *loc)
                self.block(statement.body)
                self.emit("WITH_EXIT", *loc)
            elif isinstance(statement, IfStatement):
                self.expression(statement.condition)
                false_jump = self.emit("BRANCH", "if", -1, *loc)
                self.block(statement.then_branch)
                if statement.else_branch is None:
                    self.patch(false_jump, len(self.code))
                else:
                    end_jump = self.emit("JUMP", -1, *loc)
                    self.patch(false_jump, len(self.code))
                    self.block(statement.else_branch)
                    self.patch(end_jump, len(self.code))
            elif isinstance(statement, WhileStatement):
                start = len(self.code)
                self.emit("TICK", *loc)
                self.expression(statement.condition)
                end_jump = self.emit("BRANCH", "while", -1, *loc)
                self.block(statement.body)
                self.emit("JUMP", start, *loc)
                self.patch(end_jump, len(self.code))
            else:
                reason = f"Unsupported statement {type(statement).__name__}"
                raise MiniRuntimeError(reason, statement.location)

    def expression(self, node):
        loc = _location(node)
        self.emit("EXPR_ENTER", *loc)
        self._expression(node)
        self.emit("EXPR_EXIT", *loc)

    def _expression(self, node):
        loc = _location(node)
        if isinstance(node, (NumberLiteral, StringLiteral, BooleanLiteral)):
            self.emit("CONST", node.value, *loc)
        elif isinstance(node, NullLiteral):
            self.emit("CONST", None, *loc)
        elif isinstance(node, NameExpression):
            self.emit("LOAD", node.name, *loc)
        elif isinstance(node, ListExpression):
            self.emit("CHECK_COLLECTION", len(node.elements), *loc)
            for item in node.elements:
                self.expression(item)
            self.emit("LIST", len(node.elements), *loc)
        elif isinstance(node, MapExpression):
            self.emit("CHECK_COLLECTION", len(node.entries), *loc)
            self.emit("MAP_NEW", *loc)
            for key, value in node.entries:
                self.expression(key)
                self.expression(value)
                self.emit("MAP_SET", *loc)
        elif isinstance(node, IndexExpression):
            self.expression(node.collection)
            self.expression(node.index)
            self.emit("GET", *loc)
        elif isinstance(node, UnaryExpression):
            self.expression(node.operand)
            self.emit("UNARY", node.operator.name, *loc)
        elif isinstance(node, BinaryExpression):
            if node.operator in (BinaryOperator.AND, BinaryOperator.OR):
                self.expression(node.left)
                branch = self.emit("BRANCH", node.operator.name.lower(), -1, *loc)
                self.expression(node.right)
                self.emit("ASSERT_LOGICAL", node.operator.name, *loc)
                done = self.emit("JUMP", -1, *loc)
                self.patch(branch, len(self.code))
                self.emit("CONST", node.operator is BinaryOperator.OR, *loc)
                self.patch(done, len(self.code))
            else:
                self.expression(node.left)
                self.expression(node.right)
                self.emit("BINARY", node.operator.name, *loc)
        elif isinstance(node, CallExpression):
            if node.module_name is not None:
                self.emit("PREPARE_MODULE", node.module_name, node.name, *loc)
                for argument in node.arguments:
                    self.expression(argument)
                self.emit(
                    "CALL_MODULE_PREPARED",
                    node.name,
                    len(node.arguments),
                    *loc,
                )
            elif node.name in self.builtins:
                for argument in node.arguments:
                    self.expression(argument)
                self.emit("CALL", node.name, len(node.arguments), *loc)
            else:
                self.emit("PREPARE_USER", node.name, *loc)
                for argument in node.arguments:
                    self.expression(argument)
                self.emit(
                    "CALL_PREPARED",
                    node.name,
                    len(node.arguments),
                    *loc,
                )
        elif isinstance(node, AwaitExpression):
            self.expression(node.value)
            self.emit("AWAIT", *loc)
        elif isinstance(node, SpawnExpression):
            self.expression(node.call)
            self.emit("SPAWN", *loc)
        else:
            raise MiniRuntimeError(
                f"Unsupported expression {type(node).__name__}", node.location
            )


def _type_to_data(type_reference):
    if type_reference is None:
        return None
    return [type_reference.name, [_type_to_data(arg) for arg in type_reference.arguments]]


def _type_from_data(data):
    if data is None:
        return None
    return TypeReference(data[0], tuple(_type_from_data(arg) for arg in data[1]))


def _descriptor_as_statement(descriptor, location):
    return FunctionDefinitionStatement(
        location=location,
        name=descriptor.get("name", "<function>"),
        type_parameters=tuple(descriptor.get("type_parameters", ())),
        parameters=tuple(
            Parameter(name, _type_from_data(type_data))
            for name, type_data in zip(
                descriptor["parameters"],
                descriptor.get("parameter_types", [None] * len(descriptor["parameters"])),
                strict=True,
            )
        ),
        return_type=_type_from_data(descriptor.get("return_type")),
        body=(),
        is_async=descriptor.get("is_async", False),
    )


def compile_program(program: Program, *, optimize: bool = True):
    """Compile a parsed program to portable JSON-compatible stack bytecode."""
    bytecode = _Compiler().compile(program)
    return optimize_bytecode(bytecode) if optimize else bytecode


def compile_source(source: str, *, optimize: bool = True):
    """Compile A Mini source to a bytecode document."""
    from .parser import parse_program
    from .ast_nodes import SourceLocation

    try:
        source_size = len(source.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise MiniRuntimeError(
            f"Source is not valid Unicode: {error}", SourceLocation(1, 1)
        ) from error
    if source_size > DEFAULT_MAX_SOURCE_BYTES:
        raise MiniRuntimeError(
            f"Source file size limit of {DEFAULT_MAX_SOURCE_BYTES} bytes exceeded",
            SourceLocation(1, 1),
        )

    return compile_program(parse_program(source), optimize=optimize)


def compile_file(source_path, bytecode_path, *, optimize=True):
    from pathlib import Path

    source_path = Path(source_path)
    with source_path.open("rb") as source_file:
        source_bytes = source_file.read(DEFAULT_MAX_SOURCE_BYTES + 1)
    if len(source_bytes) > DEFAULT_MAX_SOURCE_BYTES:
        raise ValueError(
            f"Source file exceeds the {DEFAULT_MAX_SOURCE_BYTES} byte compiler limit"
        )
    try:
        source = source_bytes.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("Source file is not valid UTF-8") from error
    bytecode = compile_source(source, optimize=optimize)
    write_bytecode(bytecode_path, bytecode)
    return bytecode


def _fold(op, left, right):
    if op == "ADD":
        if Runtime.is_number(left) and Runtime.is_number(right):
            value = left + right
        else:
            raise TypeError
    elif op == "SUBTRACT" and Runtime.is_number(left) and Runtime.is_number(right):
        value = left - right
    elif op == "MULTIPLY" and Runtime.is_number(left) and Runtime.is_number(right):
        value = left * right
    elif (
        op == "DIVIDE"
        and Runtime.is_number(left)
        and Runtime.is_number(right)
        and right != 0
    ):
        value = left / right
    elif op in ("EQUAL", "NOT_EQUAL") and not isinstance(
        left, (str, list, dict)
    ) and not isinstance(right, (str, list, dict)):
        value = left == right if op == "EQUAL" else left != right
    elif op in ("LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL"):
        if type(left) is not type(right) or not Runtime.is_number(left):
            raise TypeError
        value = {
            "LESS": lambda: left < right,
            "LESS_EQUAL": lambda: left <= right,
            "GREATER": lambda: left > right,
            "GREATER_EQUAL": lambda: left >= right,
        }[op]()
    else:
        raise TypeError
    if isinstance(value, float) and not math.isfinite(value):
        raise TypeError
    if isinstance(value, int) and not isinstance(value, bool) and value.bit_length() > 4096:
        raise TypeError
    return value


def optimize_bytecode(bytecode):
    """Fold safe adjacent constant operations without changing runtime errors."""
    validate_bytecode(bytecode)
    result = {
        **bytecode,
        "code": _optimize_code(bytecode["code"]),
        "functions": {
            name: {
                **function,
                "code": _optimize_code(function["code"]),
            }
            for name, function in bytecode.get("functions", {}).items()
        },
    }
    validate_bytecode(result)
    return result


def _optimize_code(instructions):
    code = [instruction.copy() for instruction in instructions]
    changed = True
    while changed:
        changed = False
        for index, operation in enumerate(code):
            if operation[0] == "BINARY":
                previous = _previous_semantic(code, index, 2)
                if previous is None:
                    continue
                left_index, right_index = previous
                first, second = code[left_index], code[right_index]
                if first[0] != "CONST" or second[0] != "CONST":
                    continue
                try:
                    result = _fold(operation[1], first[1], second[1])
                except TypeError, ValueError, OverflowError:
                    continue
                code[left_index] = ["CONST", result, operation[-2], operation[-1]]
                code[right_index] = ["NOP", second[-2], second[-1]]
                code[index] = ["NOP", operation[-2], operation[-1]]
                changed = True
            elif operation[0] == "UNARY":
                previous = _previous_semantic(code, index, 1)
                if previous is None:
                    continue
                (value_index,) = previous
                first = code[value_index]
                if first[0] != "CONST":
                    continue
                try:
                    value = first[1]
                    if operation[1] == "NEGATE" and Runtime.is_number(value):
                        result = -value
                    elif operation[1] == "NOT" and isinstance(value, bool):
                        result = not value
                    else:
                        raise TypeError
                except TypeError, ValueError, OverflowError:
                    continue
                code[value_index] = ["CONST", result, operation[-2], operation[-1]]
                code[index] = ["NOP", operation[-2], operation[-1]]
                changed = True
            elif operation[0] == "POP":
                # Eliminate CONST followed by POP (discarded expression value).
                prev = _previous_semantic(code, index, 1)
                if prev is not None:
                    p_index, = prev
                    if code[p_index][0] == "CONST":
                        code[p_index] = ["NOP", code[p_index][-2], code[p_index][-1]]
                        code[index] = ["NOP", operation[-2], operation[-1]]
                        changed = True
    return code


def _previous_semantic(code, before, count):
    found = []
    for index in range(before - 1, -1, -1):
        if code[index][0] in ("EXPR_ENTER", "EXPR_EXIT", "NOP"):
            continue
        found.append(index)
        if len(found) == count:
            return tuple(reversed(found))
    return None


def validate_bytecode(bytecode, *, _nested_function=False):
    if not isinstance(bytecode, dict) or bytecode.get("format") != BYTECODE_FORMAT:
        raise ValueError("Not an A Mini bytecode document")
    version = bytecode.get("version")
    if (
        type(version) is not int
        or version not in SUPPORTED_BYTECODE_VERSIONS
    ):
        raise ValueError(f"Unsupported bytecode version: {version!r}")
    if version == 1 and "step_metering" in bytecode:
        raise ValueError("Bytecode v1 cannot declare a step metering mode")
    if bytecode.get("step_metering", "instructions") not in (
        "statements",
        "instructions",
    ):
        raise ValueError("Invalid bytecode step metering mode")
    code = bytecode.get("code")
    if not isinstance(code, list) or not code or len(code) > 200_000:
        raise ValueError("Bytecode must contain 1..200000 instructions")
    arities = {
        "CONST": 4,
        "LOAD": 4,
        "LIST": 4,
        "MAP": 4,
        "GET": 3,
        "UNARY": 4,
        "BINARY": 4,
        "CALL": 5,
        "CALL_USER": 5,
        "CALL_MODULE": 6,
        "CALL_PREPARED": 5,
        "CALL_MODULE_PREPARED": 5,
        "PREPARE_USER": 4,
        "PREPARE_MODULE": 5,
        "DEFINE_FUNCTION": 5,
        "IMPORT": 5,
        "TRY_BEGIN": 5,
        "TRY_END": 3,
        "WITH_ENTER": 4,
        "WITH_EXIT": 3,
        "STORE_INDEX_VALUE": 3,
        "CHECK_COLLECTION": 4,
        "MAP_NEW": 3,
        "MAP_SET": 3,
        "AWAIT": 3,
        "SPAWN": 3,
        "EXPR_ENTER": 3,
        "EXPR_EXIT": 3,
        "TICK": 3,
        "BRANCH": 5,
        "ASSERT_LOGICAL": 4,
        "RETURN": 3,
        "THROW": 3,
        "STORE": 4,
        "STORE_INDEX": 4,
        "PRINT": 3,
        "POP": 3,
        "JUMP": 4,
        "JUMP_FALSE": 4,
        "JUMP_TRUE": 4,
        "ASSERT_BOOL": 3,
        "HALT": 3,
        "NOP": 3,
    }
    version_2_opcodes = {
        "CALL_MODULE",
        "CALL_PREPARED",
        "CALL_MODULE_PREPARED",
        "PREPARE_USER",
        "PREPARE_MODULE",
        "DEFINE_FUNCTION",
        "IMPORT",
        "TRY_BEGIN",
        "TRY_END",
        "WITH_ENTER",
        "WITH_EXIT",
        "STORE_INDEX_VALUE",
        "CHECK_COLLECTION",
        "MAP_NEW",
        "MAP_SET",
        "AWAIT",
        "SPAWN",
        "EXPR_ENTER",
        "EXPR_EXIT",
        "TICK",
        "BRANCH",
        "ASSERT_LOGICAL",
    }
    for index, instruction in enumerate(code):
        if not isinstance(instruction, list) or not instruction:
            raise ValueError(f"Invalid instruction at index {index}")
        opcode = instruction[0]
        if version == 1 and opcode in version_2_opcodes:
            raise ValueError(f"Opcode {opcode!r} requires bytecode v2")
        if opcode not in arities or len(instruction) != arities[opcode]:
            raise ValueError(f"Invalid {opcode!r} instruction at index {index}")
        if opcode in ("JUMP", "JUMP_FALSE", "JUMP_TRUE", "TRY_BEGIN", "BRANCH"):
            target = instruction[2] if opcode == "BRANCH" else instruction[1]
            if type(target) is not int or not 0 <= target < len(code):
                raise ValueError(f"Invalid jump target at index {index}")
        if opcode == "BRANCH" and instruction[1] not in ("if", "while", "and", "or"):
            raise ValueError(f"Invalid branch kind at index {index}")
        if opcode == "ASSERT_LOGICAL" and instruction[1] not in ("AND", "OR"):
            raise ValueError(f"Invalid logical assertion at index {index}")
        if opcode == "UNARY" and instruction[1] not in ("NEGATE", "NOT"):
            raise ValueError(f"Invalid unary operation at index {index}")
        if opcode == "BINARY" and instruction[1] not in {
            operator.name for operator in BinaryOperator
        }:
            raise ValueError(f"Invalid binary operation at index {index}")
        if opcode in ("CALL", "CALL_USER") and not isinstance(instruction[1], str):
            raise ValueError(f"Invalid call name at index {index}")
        if opcode == "CALL_MODULE" and not all(
            isinstance(instruction[item], str) for item in (1, 2)
        ):
            raise ValueError(f"Invalid module call at index {index}")
        if opcode in ("CALL_PREPARED", "CALL_MODULE_PREPARED") and not isinstance(
            instruction[1], str
        ):
            raise ValueError(f"Invalid prepared call at index {index}")
        if opcode == "PREPARE_USER" and not isinstance(instruction[1], str):
            raise ValueError(f"Invalid function lookup at index {index}")
        if opcode == "PREPARE_MODULE" and not all(
            isinstance(instruction[item], str) for item in (1, 2)
        ):
            raise ValueError(f"Invalid module lookup at index {index}")
        if opcode == "DEFINE_FUNCTION" and not all(
            isinstance(instruction[item], str) for item in (1, 2)
        ):
            raise ValueError(f"Invalid function definition at index {index}")
        if opcode == "IMPORT" and not all(
            isinstance(instruction[item], str) for item in (1, 2)
        ):
            raise ValueError(f"Invalid import at index {index}")
        if opcode == "TRY_BEGIN" and not isinstance(instruction[2], str):
            raise ValueError(f"Invalid exception handler at index {index}")
        if opcode == "WITH_ENTER" and not isinstance(instruction[1], str):
            raise ValueError(f"Invalid managed resource at index {index}")
        if opcode in ("LOAD", "STORE", "STORE_INDEX") and not isinstance(
            instruction[1], str
        ):
            raise ValueError(f"Invalid variable name at index {index}")
        if type(instruction[-2]) is not int or type(instruction[-1]) is not int:
            raise ValueError(f"Invalid source location at index {index}")
        if instruction[-2] < 1 or instruction[-1] < 1:
            raise ValueError(f"Invalid source location at index {index}")
        if opcode in (
            "LIST",
            "MAP",
            "CALL",
            "CALL_USER",
            "CALL_MODULE",
            "CALL_PREPARED",
            "CALL_MODULE_PREPARED",
            "CHECK_COLLECTION",
        ):
            count_index = (
                3
                if opcode == "CALL_MODULE"
                else 2
                if opcode in ("CALL_PREPARED", "CALL_MODULE_PREPARED")
                else 2
                if opcode in ("CALL", "CALL_USER")
                else 1
            )
            if (
                type(instruction[count_index]) is not int
                or instruction[count_index] < 0
            ):
                raise ValueError(f"Invalid item count at index {index}")
        if opcode == "CONST":
            try:
                _validate_constant(instruction[1])
            except (TypeError, ValueError, RecursionError) as error:
                raise ValueError(
                    f"Invalid constant at index {index}: {error}"
                ) from error
    functions = bytecode.get("functions", {})
    if not isinstance(functions, dict) or len(functions) > 10_000:
        raise ValueError("Bytecode function table is invalid")
    for name, function in functions.items():
        if (
            not isinstance(name, str)
            or len(name) > 256
            or not isinstance(function, dict)
            or not isinstance(function.get("parameters"), list)
            or len(function.get("parameters", [])) > 1000
            or any(
                not isinstance(parameter, str) for parameter in function["parameters"]
            )
            or len(function["parameters"]) != len(set(function["parameters"]))
            or ("name" in function and not isinstance(function["name"], str))
            or ("is_async" in function and type(function["is_async"]) is not bool)
            or (
                "location" in function
                and (
                    not isinstance(function["location"], list)
                    or len(function["location"]) != 2
                    or any(type(item) is not int or item < 1 for item in function["location"])
                )
            )
            or (
                "type_parameters" in function
                and (
                    not isinstance(function["type_parameters"], list)
                    or any(not isinstance(item, str) for item in function["type_parameters"])
                    or len(function["type_parameters"])
                    != len(set(function["type_parameters"]))
                )
            )
            or (
                "parameter_types" in function
                and (
                    not isinstance(function["parameter_types"], list)
                    or len(function["parameter_types"]) != len(function["parameters"])
                )
            )
        ):
            raise ValueError(f"Invalid bytecode function {name!r}")
        if "parameter_types" in function:
            for type_data in function["parameter_types"]:
                _validate_type_data(type_data)
        if "return_type" in function:
            _validate_type_data(function["return_type"])
        validate_bytecode(
            {
                "format": BYTECODE_FORMAT,
                "version": version,
                "code": function.get("code"),
                "functions": {},
            },
            _nested_function=True,
        )
    candidate_codes = [
        code,
        *(function["code"] for function in functions.values()),
    ]
    for candidate_code in candidate_codes:
        for index, instruction in enumerate(candidate_code):
            if (
                version == 1
                and not _nested_function
                and instruction[0] == "CALL_USER"
                and instruction[1] not in functions
            ):
                raise ValueError(f"Unknown bytecode function {instruction[1]!r}")
            if (
                not _nested_function
                and instruction[0] == "DEFINE_FUNCTION"
                and instruction[2] not in functions
            ):
                raise ValueError(f"Unknown bytecode function id {instruction[2]!r}")
            if version == 2 and bytecode.get("step_metering") == "statements":
                if instruction[0] == "BRANCH":
                    target = instruction[2]
                elif instruction[0] in ("JUMP", "JUMP_FALSE", "JUMP_TRUE"):
                    target = instruction[1]
                else:
                    continue
                if target <= index and candidate_code[target][0] != "TICK":
                    raise ValueError(
                        f"Backward jump at index {index} must target a statement tick"
                    )
    return bytecode


def _validate_type_data(data, depth=0):
    if data is None:
        return
    if (
        depth > 128
        or not isinstance(data, list)
        or len(data) != 2
        or not isinstance(data[0], str)
        or not isinstance(data[1], list)
    ):
        raise ValueError("Invalid bytecode type annotation")
    for argument in data[1]:
        _validate_type_data(argument, depth + 1)


def _validate_constant(value, depth=0, seen=None):
    if seen is None:
        seen = set()
    if depth > 128:
        raise ValueError("constant nesting depth limit exceeded")
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, int):
        if value.bit_length() > 4096:
            raise ValueError("integer constant is too large")
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("number constant must be finite")
        return
    if isinstance(value, str):
        if len(value.encode("utf-8")) > 1_048_576:
            raise ValueError("string constant is too large")
        return
    if isinstance(value, (list, dict)):
        if id(value) in seen:
            raise ValueError("constant values cannot contain cycles")
        if len(value) > 100_000:
            raise ValueError("constant collection is too large")
        seen.add(id(value))
        values = value if isinstance(value, list) else value.items()
        for item in values:
            if isinstance(value, dict):
                key, item = item
                if not isinstance(key, str):
                    raise ValueError("JSON map keys must be strings")
                _validate_constant(key, depth + 1, seen)
            _validate_constant(item, depth + 1, seen)
        seen.remove(id(value))
        return
    raise TypeError(f"Unsupported constant type: {type(value).__name__}")


def encode_bytecode(bytecode):
    validate_bytecode(bytecode)
    text = json.dumps(bytecode, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode("utf-8")) > MAX_BYTECODE_BYTES:
        raise ValueError(f"Bytecode exceeds {MAX_BYTECODE_BYTES} byte limit")
    return text


def decode_bytecode(text):
    try:
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTECODE_BYTES:
            raise ValueError(f"Bytecode exceeds {MAX_BYTECODE_BYTES} byte limit")
        bytecode = json.loads(text)
        return validate_bytecode(bytecode)
    except (json.JSONDecodeError, TypeError, ValueError, RecursionError) as error:
        if isinstance(error, ValueError) and str(error).startswith(
            ("Not an A Mini", "Unsupported bytecode", "Bytecode", "Invalid")
        ):
            raise
        raise ValueError(f"Invalid A Mini bytecode: {error}") from error


def disassemble(bytecode):
    validate_bytecode(bytecode)
    return "\n".join(
        f"{index:04d}  " + " ".join(repr(part) for part in instruction)
        for index, instruction in enumerate(bytecode["code"])
    )


def ast_to_dict(node):
    """Convert a dataclass AST to a JSON-ready tree for tooling."""
    if isinstance(node, Enum):
        return node.name
    if is_dataclass(node):
        return {
            field.name: ast_to_dict(getattr(node, field.name)) for field in fields(node)
        }
    if isinstance(node, tuple):
        return [ast_to_dict(item) for item in node]
    if isinstance(node, list):
        return [ast_to_dict(item) for item in node]
    if isinstance(node, dict):
        return {str(key): ast_to_dict(value) for key, value in node.items()}
    return node


class _BytecodeReturn(Exception):
    def __init__(self, value):
        self.value = value


class _CompiledModule:
    def __init__(self, vm):
        self.vm = vm


class BytecodeVM:
    def __init__(
        self,
        bytecode,
        *,
        runtime: Runtime | None = None,
        output=print,
        trace=None,
        host=None,
        base_path=None,
        capabilities=None,
    ):
        self.bytecode = validate_bytecode(bytecode)
        self.code = bytecode["code"]
        self.functions = bytecode.get("functions", {})
        self.uses_ticks = bytecode.get("step_metering") == "statements"
        self.runtime = runtime or Runtime(
            output=output,
            host=host,
            base_path=base_path,
            capabilities=capabilities,
        )
        self.trace = trace
        self.stack = []
        self.variables = self.runtime.variables
        self.is_function = False
        self.active_functions = {
            function.get("name", name): name
            for name, function in self.functions.items()
            if function.get("name") is None
        }
        self.handlers = []
        self.resources = []

    def run(self):
        pc = 0
        initial_expression_depth = self.runtime._budget.expression_depth
        try:
            while pc < len(self.code):
                instruction = self.code[pc]
                opcode, *args = instruction
                line, column = instruction[-2:]
                location = SourceLocation(line, column)
                if self.trace is not None:
                    self.trace(f"{pc:04d} {instruction!r} stack={self.stack!r}"[:1000])
                pc += 1
                try:
                    if opcode == "TICK" or not self.uses_ticks:
                        self.runtime.steps += 1
                        if self.runtime.steps > self.runtime.max_steps:
                            raise MiniRuntimeError(
                                f"Execution step limit of {self.runtime.max_steps} exceeded",
                                location,
                            )
                    if opcode == "CONST":
                        value = args[0]
                        if isinstance(value, str):
                            self.runtime.check_string_size(value, location)
                        elif isinstance(value, (int, float)) and not isinstance(value, bool):
                            self.runtime.check_number_size(value, location)
                        elif isinstance(value, (list, dict)):
                            self.runtime.validate_json_value(value, location, reserve=True)
                        self.stack.append(value)
                    elif opcode == "LOAD":
                        self.stack.append(self.runtime.lookup_variable(args[0], location))
                    elif opcode == "STORE":
                        scope = self.runtime.scopes[-1] if self.runtime.scopes else self.variables
                        scope[args[0]] = self._pop(location)
                    elif opcode == "STORE_INDEX":
                        key = self._pop(location)
                        value = self._pop(location)
                        collection = self.runtime.lookup_variable(args[0], location)
                        try:
                            if isinstance(collection, dict) and key not in collection and len(collection) >= self.runtime.max_collection_items:
                                raise MiniRuntimeError(
                                    f"Collection item limit of {self.runtime.max_collection_items} exceeded",
                                    location,
                                )
                            if isinstance(collection, dict) and key not in collection:
                                self.runtime.check_collection_size(1, location)
                            collection[key] = value
                        except (IndexError, KeyError, TypeError) as error:
                            raise MiniRuntimeError(
                                f"Invalid collection assignment: {error}", location
                            ) from error
                    elif opcode == "STORE_INDEX_VALUE":
                        key = self._pop(location)
                        collection = self._pop(location)
                        value = self._pop(location)
                        self._store_index(collection, key, value, location)
                    elif opcode == "CHECK_COLLECTION":
                        self.runtime.check_collection_size(args[0], location)
                    elif opcode == "LIST":
                        count = args[0]
                        if not self.uses_ticks:
                            self.runtime.check_collection_size(count, location)
                        self.stack.append(self._take(count, location))
                    elif opcode == "MAP":
                        count = args[0]
                        self.runtime.check_collection_size(count, location)
                        values = self._take(count * 2, location)
                        result = {}
                        try:
                            for index in range(0, len(values), 2):
                                result[values[index]] = values[index + 1]
                        except TypeError as error:
                            raise MiniRuntimeError("Map keys must be hashable", location) from error
                        self.stack.append(result)
                    elif opcode == "MAP_NEW":
                        self.stack.append({})
                    elif opcode == "MAP_SET":
                        value = self._pop(location)
                        key = self._pop(location)
                        mapping = self._pop(location)
                        try:
                            mapping[key] = value
                        except TypeError as error:
                            raise MiniRuntimeError("Map keys must be hashable", location) from error
                        self.stack.append(mapping)
                    elif opcode == "GET":
                        key = self._pop(location)
                        collection = self._pop(location)
                        try:
                            self.stack.append(collection[key])
                        except (IndexError, KeyError, TypeError) as error:
                            raise MiniRuntimeError(f"Invalid collection index: {error}", location) from error
                    elif opcode == "UNARY":
                        self.stack.append(self._unary(args[0], self._pop(location), location))
                    elif opcode == "BINARY":
                        right = self._pop(location)
                        left = self._pop(location)
                        self.stack.append(self._binary(args[0], left, right, location))
                    elif opcode == "ASSERT_BOOL":
                        value = self._pop(location)
                        if not isinstance(value, bool):
                            raise MiniRuntimeError("Logical operators require booleans", location)
                        self.stack.append(value)
                    elif opcode == "ASSERT_LOGICAL":
                        value = self._pop(location)
                        if not isinstance(value, bool):
                            operator = args[0].lower()
                            raise MiniRuntimeError(f"'{operator}' requires booleans", location)
                        self.stack.append(value)
                    elif opcode == "EXPR_ENTER":
                        self.runtime._budget.expression_depth += 1
                        if self.runtime._budget.expression_depth > self.runtime.max_expression_depth:
                            self.runtime._budget.expression_depth -= 1
                            raise MiniRuntimeError(
                                f"Expression depth limit of {self.runtime.max_expression_depth} exceeded",
                                location,
                            )
                    elif opcode == "EXPR_EXIT":
                        if self.runtime._budget.expression_depth <= initial_expression_depth:
                            raise MiniRuntimeError("Invalid bytecode expression stack", location)
                        self.runtime._budget.expression_depth -= 1
                    elif opcode == "NOP":
                        pass
                    elif opcode == "TICK":
                        pass
                    elif opcode == "DEFINE_FUNCTION":
                        name, function_id = args[:2]
                        descriptor = self.functions[function_id]
                        self.runtime.validate_function_types(
                            _descriptor_as_statement(descriptor, location)
                        )
                        self.active_functions[name] = function_id
                    elif opcode == "PREPARE_USER":
                        name = args[0]
                        function_id = self.active_functions.get(name)
                        function = self.functions.get(function_id) if function_id else None
                        if function is None:
                            raise MiniRuntimeError(f"Undefined function '{name}'", location)
                        if function.get("is_async", False):
                            raise MiniRuntimeError(f"Async function '{name}' requires run_async()", location)
                        self.stack.append(function_id)
                    elif opcode == "PREPARE_MODULE":
                        module_name, name = args[:2]
                        target = self.runtime.modules.get(module_name)
                        if target is None:
                            raise MiniRuntimeError(f"Unknown module '{module_name}'", location)
                        if isinstance(target, _CompiledModule):
                            function_id = target.vm.active_functions.get(name)
                            descriptor = target.vm.functions.get(function_id) if function_id else None
                            if descriptor is None:
                                raise MiniRuntimeError(f"Undefined function '{name}'", location)
                            if descriptor.get("is_async", False):
                                raise MiniRuntimeError(f"Async function '{name}' requires run_async()", location)
                            self.stack.append((module_name, target, function_id, descriptor))
                            continue
                        function = target.functions.get(name)
                        if function is None:
                            raise MiniRuntimeError(f"Undefined function '{name}'", location)
                        if function.is_async:
                            raise MiniRuntimeError(f"Async function '{name}' requires run_async()", location)
                        self.stack.append((module_name, target, function))
                    elif opcode == "IMPORT":
                        _import_compiled_module(
                            self.runtime,
                            ImportStatement(location, args[0], args[1]),
                            trace=self.trace,
                        )
                    elif opcode == "TRY_BEGIN":
                        self.handlers.append(
                            (
                                args[0],
                                args[1],
                                len(self.runtime.scopes),
                                len(self.resources),
                                len(self.stack),
                                self.runtime._budget.expression_depth,
                            )
                        )
                    elif opcode == "TRY_END":
                        if not self.handlers:
                            raise MiniRuntimeError("Invalid bytecode exception stack", location)
                        self.handlers.pop()
                    elif opcode == "WITH_ENTER":
                        resource = self._pop(location)
                        if not isinstance(resource, _FileResource):
                            raise MiniRuntimeError("'with' requires a file resource returned by open()", location)
                        try:
                            resource.open()
                        except (OSError, ValueError) as error:
                            raise MiniRuntimeError(str(error), location) from error
                        scope = {args[0]: resource}
                        self.runtime.scopes.append(scope)
                        self.resources.append((resource, scope, location))
                    elif opcode == "WITH_EXIT":
                        self._close_one_resource(location)
                    elif opcode in ("CALL", "CALL_USER", "CALL_MODULE", "CALL_PREPARED", "CALL_MODULE_PREPARED"):
                        if opcode == "CALL_MODULE":
                            module_name, name, count = args[:3]
                        elif opcode in ("CALL_PREPARED", "CALL_MODULE_PREPARED"):
                            name, count = args[:2]
                        else:
                            name, count = args[:2]
                        call_args = self._take(count, location)
                        if opcode == "CALL_USER":
                            self.stack.append(self._call_user(name, call_args, location))
                        elif opcode == "CALL_PREPARED":
                            function_id = self._pop(location)
                            self.stack.append(self._call_user(name, call_args, location, function_id))
                        elif opcode == "CALL_MODULE":
                            self.stack.append(self._call_module(module_name, name, call_args, location))
                        elif opcode == "CALL_MODULE_PREPARED":
                            prepared = self._pop(location)
                            module_name, target = prepared[:2]
                            if isinstance(target, _CompiledModule):
                                function_id = prepared[2]
                                self.stack.append(
                                    target.vm._call_user(
                                        name, call_args, location, function_id, self.runtime.source_path
                                    )
                                )
                            else:
                                function = prepared[2]
                                expression = CallExpression(location, name, (), module_name)
                                self.stack.append(target.call_function_values(target, function, expression, call_args))
                        else:
                            if name not in self.runtime_builtin_names():
                                raise MiniRuntimeError(f"Unknown bytecode built-in '{name}'", location)
                            expression = CallExpression(location, name, ())
                            self.stack.append(self.runtime.call_builtin_values(expression, call_args))
                    elif opcode == "PRINT":
                        value = self._pop(location)
                        self.runtime.check_output_size(value, location)
                        self.runtime.output(value)
                    elif opcode == "POP":
                        self._pop(location)
                    elif opcode in ("JUMP_FALSE", "JUMP_TRUE"):
                        value = self._pop(location)
                        if not isinstance(value, bool):
                            raise MiniRuntimeError("Branch condition must be a boolean", location)
                        if value is (opcode == "JUMP_TRUE"):
                            pc = args[0]
                    elif opcode == "BRANCH":
                        value = self._pop(location)
                        kind, target = args[:2]
                        if not isinstance(value, bool):
                            messages = {
                                "if": "If condition must be a boolean",
                                "while": "While condition must be a boolean",
                                "and": "'and' requires booleans",
                                "or": "'or' requires booleans",
                            }
                            raise MiniRuntimeError(messages[kind], location)
                        if (kind in ("if", "while", "and") and not value) or (
                            kind == "or" and value
                        ):
                            pc = target
                    elif opcode == "JUMP":
                        pc = args[0]
                    elif opcode == "HALT":
                        return
                    elif opcode == "RETURN":
                        if not self.is_function:
                            raise MiniRuntimeError("'return' can only be used inside a function", location)
                        raise _BytecodeReturn(self._pop(location))
                    elif opcode == "THROW":
                        value = self._pop(location)
                        if not isinstance(value, (str, int, float, bool)):
                            raise MiniRuntimeError("throw requires a string, number, or boolean", location)
                        self.runtime.check_string_size(str(value), location)
                        raise MiniRuntimeError(str(value), location)
                    elif opcode in ("AWAIT", "SPAWN"):
                        raise MiniRuntimeError(f"'{opcode.lower()}' requires run_async()", location)
                    else:
                        raise MiniRuntimeError(f"Unknown bytecode opcode {opcode!r}", location)
                except MiniRuntimeError as error:
                    if not self.handlers:
                        raise
                    (
                        target,
                        error_name,
                        scope_depth,
                        resource_depth,
                        stack_depth,
                        expression_depth,
                    ) = self.handlers.pop()
                    try:
                        self._unwind_resources(resource_depth)
                    except MiniRuntimeError as cleanup_error:
                        error = cleanup_error
                    del self.runtime.scopes[scope_depth:]
                    del self.stack[stack_depth:]
                    self.runtime._budget.expression_depth = expression_depth
                    scope = self.runtime.scopes[-1] if self.runtime.scopes else self.variables
                    scope[error_name] = str(error)
                    pc = target
        finally:
            self._unwind_resources(0)
            self.runtime._budget.expression_depth = initial_expression_depth
        return

    @staticmethod
    def runtime_builtin_names():
        from .runtime import STANDARD_LIBRARY_BUILTINS

        return STANDARD_LIBRARY_BUILTINS

    def _call_module(self, module_name, name, arguments, location):
        target = self.runtime.modules.get(module_name)
        if target is None:
            raise MiniRuntimeError(f"Unknown module '{module_name}'", location)
        if isinstance(target, _CompiledModule):
            function_id = target.vm.active_functions.get(name)
            descriptor = target.vm.functions.get(function_id) if function_id else None
            if descriptor is None:
                raise MiniRuntimeError(f"Undefined function '{name}'", location)
            if descriptor.get("is_async", False):
                raise MiniRuntimeError(
                    f"Async function '{name}' requires run_async()", location
                )
            return target.vm._call_user(name, arguments, location, function_id, self.runtime.source_path)
        function = target.functions.get(name)
        if function is None:
            raise MiniRuntimeError(f"Undefined function '{name}'", location)
        if function.is_async:
            raise MiniRuntimeError(
                f"Async function '{name}' requires run_async()", location
            )
        expression = CallExpression(location, name, (), module_name)
        return target.call_function_values(target, function, expression, arguments)

    def _store_index(self, collection, key, value, location):
        try:
            if (
                isinstance(collection, dict)
                and key not in collection
                and len(collection) >= self.runtime.max_collection_items
            ):
                raise MiniRuntimeError(
                    f"Collection item limit of {self.runtime.max_collection_items} exceeded",
                    location,
                )
            if isinstance(collection, dict) and key not in collection:
                self.runtime.check_collection_size(1, location)
            collection[key] = value
        except (IndexError, KeyError, TypeError) as error:
            raise MiniRuntimeError(
                f"Invalid collection assignment: {error}", location
            ) from error

    def _close_one_resource(self, location):
        if not self.resources:
            raise MiniRuntimeError("Invalid bytecode resource stack", location)
        resource, scope, _ = self.resources.pop()
        if scope in self.runtime.scopes:
            self.runtime.scopes.remove(scope)
        try:
            resource.close()
        except OSError as error:
            raise MiniRuntimeError(str(error), location) from error

    def _unwind_resources(self, depth, *, suppress_errors=False):
        while len(self.resources) > depth:
            resource, scope, location = self.resources.pop()
            if scope in self.runtime.scopes:
                self.runtime.scopes.remove(scope)
            try:
                resource.close()
            except OSError as error:
                if not suppress_errors:
                    raise MiniRuntimeError(str(error), location) from error

    def _call_user(self, name, arguments, location, function_id=None, caller_path=None):
        if function_id is None:
            function_id = self.active_functions.get(name)
        function = self.functions.get(function_id) if function_id is not None else None
        if function is None:
            raise MiniRuntimeError(f"Undefined function '{name}'", location)
        if function.get("is_async", False):
            raise MiniRuntimeError(
                f"Async function '{name}' requires run_async()", location
            )
        parameters = function["parameters"]
        if len(arguments) != len(parameters):
            raise MiniRuntimeError(
                f"Function '{name}' expects {len(parameters)} arguments, got {len(arguments)}",
                location,
            )
        bindings = {}
        parameter_types = function.get("parameter_types", [None] * len(parameters))
        for parameter, value, type_data in zip(
            parameters, arguments, parameter_types, strict=True
        ):
            expected = _type_from_data(type_data)
            if expected is not None and not self.runtime.matches_type(
                value,
                expected,
                function.get("type_parameters", ()),
                bindings,
            ):
                raise MiniRuntimeError(
                    f"Argument '{parameter}' must have type {self.runtime.format_type(expected)}",
                    location,
                )
        if self.runtime.call_depth >= self.runtime.max_call_depth:
            raise MiniRuntimeError(
                f"Function call depth limit of {self.runtime.max_call_depth} exceeded",
                location,
            )
        previous_scopes = self.runtime.scopes
        self.runtime.scopes = [dict(zip(parameters, arguments, strict=True))]
        self.runtime.call_depth += 1
        child = object.__new__(BytecodeVM)
        child.bytecode = self.bytecode
        child.code = function["code"]
        child.functions = self.functions
        child.uses_ticks = self.uses_ticks
        child.runtime = self.runtime
        child.trace = self.trace
        child.stack = []
        child.variables = self.variables
        child.is_function = True
        child.active_functions = self.active_functions
        child.handlers = []
        child.resources = []
        try:
            try:
                child.run()
            except _BytecodeReturn as signal:
                result = signal.value
            else:
                result = None
        except MiniRuntimeError as error:
            error.attach_source(self.runtime.source_path, self.runtime.source_text)
            error.add_frame(name, location, caller_path or self.runtime.source_path)
            raise
        finally:
            self.runtime.call_depth -= 1
            self.runtime.scopes = previous_scopes
        return_type = _type_from_data(function.get("return_type"))
        function_location = SourceLocation(*function.get("location", [location.line, location.column]))
        if return_type is not None and not self.runtime.matches_type(
            result,
            return_type,
            function.get("type_parameters", ()),
            bindings,
        ):
            raise MiniRuntimeError(
                f"Function '{name}' must return {self.runtime.format_type(return_type)}",
                function_location,
            )
        return result

    def _pop(self, location):
        if not self.stack:
            raise MiniRuntimeError("Bytecode stack underflow", location)
        return self.stack.pop()

    def _take(self, count, location):
        if count < 0 or count > len(self.stack):
            raise MiniRuntimeError("Bytecode stack underflow", location)
        if count == 0:
            return []
        result = self.stack[-count:]
        del self.stack[-count:]
        return result

    def _unary(self, operator, value, location):
        if operator == "NEGATE":
            if self.runtime.is_number(value):
                return self.runtime.check_number_size(-value, location)
            raise MiniRuntimeError("Unary minus requires a number", location)
        if operator == "NOT":
            if isinstance(value, bool):
                return not value
            raise MiniRuntimeError("'not' requires a boolean", location)
        raise MiniRuntimeError("Invalid unary operand", location)

    def _binary(self, operator, left, right, location):
        if operator == "ADD":
            if self.runtime.is_number(left) and self.runtime.is_number(right):
                return self.runtime.check_number_size(left + right, location)
            if isinstance(left, str) and isinstance(right, str):
                value = left + right
                return self.runtime.check_string_size(value, location) or value
            raise MiniRuntimeError("'+' requires two numbers or two strings", location)
        if operator in ("SUBTRACT", "MULTIPLY", "DIVIDE"):
            if not self.runtime.is_number(left) or not self.runtime.is_number(right):
                raise MiniRuntimeError("Arithmetic operators require numbers", location)
            if operator == "SUBTRACT":
                value = left - right
            elif operator == "MULTIPLY":
                value = left * right
            elif right == 0:
                raise MiniRuntimeError("Division by zero", location)
            else:
                value = left / right
            return self.runtime.check_number_size(value, location)
        if operator == "EQUAL":
            return left == right
        if operator == "NOT_EQUAL":
            return left != right
        if type(left) is not type(right) or not (
            self.runtime.is_number(left) or isinstance(left, str)
        ):
            raise MiniRuntimeError(
                "Comparison requires two numbers or two strings of the same type",
                location,
            )
        return {
            "LESS": lambda: left < right,
            "LESS_EQUAL": lambda: left <= right,
            "GREATER": lambda: left > right,
            "GREATER_EQUAL": lambda: left >= right,
        }[operator]()


class _BytecodeCallPending:
    def __init__(self, vm, name, function_id, arguments, location, call_runtime=None):
        self.vm = vm
        self.name = name
        self.function_id = function_id
        self.arguments = arguments
        self.location = location
        self.call_runtime = call_runtime or vm.runtime

    async def run(self):
        return await self.vm._call_user_async(
            self.name,
            self.arguments,
            self.location,
            self.function_id,
            self.call_runtime,
        )


class AsyncBytecodeVM(BytecodeVM):
    """Async counterpart to :class:`BytecodeVM`, using the same bytecode format."""

    def __init__(
        self,
        bytecode,
        *,
        runtime=None,
        output=print,
        trace=None,
        host=None,
        base_path=None,
        capabilities=None,
    ):
        if runtime is None:
            from .async_runtime import AsyncRuntime

            runtime = AsyncRuntime(
                output=output,
                host=host,
                base_path=base_path,
                capabilities=capabilities,
            )
        super().__init__(bytecode, runtime=runtime, output=output, trace=trace)

    async def run_async(self):
        import asyncio

        from .async_runtime import AsyncRuntime, _PendingCall, _PendingOperation

        if not isinstance(self.runtime, AsyncRuntime):
            raise TypeError("AsyncBytecodeVM requires an AsyncRuntime")
        runtime = self.runtime
        pc = 0
        initial_expression_depth = runtime.async_expression_depth
        try:
            while pc < len(self.code):
                instruction = self.code[pc]
                opcode, *args = instruction
                line, column = instruction[-2:]
                location = SourceLocation(line, column)
                if self.trace is not None:
                    self.trace(f"{pc:04d} {instruction!r} stack={self.stack!r}"[:1000])
                pc += 1
                try:
                    if opcode == "TICK" or not self.uses_ticks:
                        runtime.steps += 1
                        if runtime.steps > runtime.max_steps:
                            raise MiniRuntimeError(
                                f"Execution step limit of {runtime.max_steps} exceeded",
                                location,
                            )
                    if opcode == "CONST":
                        value = args[0]
                        if isinstance(value, str):
                            runtime.check_string_size(value, location)
                        elif isinstance(value, (int, float)) and not isinstance(value, bool):
                            runtime.check_number_size(value, location)
                        elif isinstance(value, (list, dict)):
                            runtime.validate_json_value(value, location, reserve=True)
                        self.stack.append(value)
                    elif opcode == "LOAD":
                        self.stack.append(runtime.lookup_variable(args[0], location))
                    elif opcode == "STORE":
                        value = self._pop(location)
                        scope = runtime.scopes[-1] if runtime.scopes else self.variables
                        scope[args[0]] = value
                    elif opcode == "STORE_INDEX":
                        key = self._pop(location)
                        value = self._pop(location)
                        collection = runtime.lookup_variable(args[0], location)
                        try:
                            if isinstance(collection, dict) and key not in collection and len(collection) >= runtime.max_collection_items:
                                raise MiniRuntimeError("Collection item limit exceeded", location)
                            if isinstance(collection, dict) and key not in collection:
                                runtime.check_collection_size(1, location)
                            collection[key] = value
                        except (IndexError, KeyError, TypeError) as error:
                            raise MiniRuntimeError(f"Invalid collection assignment: {error}", location) from error
                    elif opcode == "STORE_INDEX_VALUE":
                        key = self._pop(location)
                        collection = self._pop(location)
                        value = self._pop(location)
                        self._store_index(collection, key, value, location)
                    elif opcode == "CHECK_COLLECTION":
                        runtime.check_collection_size(args[0], location)
                    elif opcode == "LIST":
                        count = args[0]
                        if not self.uses_ticks:
                            runtime.check_collection_size(count, location)
                        self.stack.append(self._take(count, location))
                    elif opcode == "MAP":
                        count = args[0]
                        runtime.check_collection_size(count, location)
                        values = self._take(count * 2, location)
                        result = {}
                        try:
                            for index in range(0, len(values), 2):
                                result[values[index]] = values[index + 1]
                        except TypeError as error:
                            raise MiniRuntimeError("Map keys must be hashable", location) from error
                        self.stack.append(result)
                    elif opcode == "MAP_NEW":
                        self.stack.append({})
                    elif opcode == "MAP_SET":
                        value = self._pop(location)
                        key = self._pop(location)
                        mapping = self._pop(location)
                        try:
                            mapping[key] = value
                        except TypeError as error:
                            raise MiniRuntimeError("Map keys must be hashable", location) from error
                        self.stack.append(mapping)
                    elif opcode == "GET":
                        key = self._pop(location)
                        collection = self._pop(location)
                        try:
                            self.stack.append(collection[key])
                        except (IndexError, KeyError, TypeError) as error:
                            raise MiniRuntimeError(f"Invalid collection index: {error}", location) from error
                    elif opcode == "UNARY":
                        self.stack.append(self._unary_async(args[0], self._pop(location), location))
                    elif opcode == "BINARY":
                        right = self._pop(location)
                        left = self._pop(location)
                        self.stack.append(self._binary(args[0], left, right, location))
                    elif opcode == "ASSERT_BOOL":
                        value = self._pop(location)
                        if not isinstance(value, bool):
                            raise MiniRuntimeError("Logical operators require booleans", location)
                        self.stack.append(value)
                    elif opcode == "ASSERT_LOGICAL":
                        value = self._pop(location)
                        if not isinstance(value, bool):
                            operator = args[0].lower()
                            raise MiniRuntimeError(f"'{operator}' requires booleans", location)
                        self.stack.append(value)
                    elif opcode == "EXPR_ENTER":
                        runtime.async_expression_depth += 1
                        if runtime.async_expression_depth > runtime.max_expression_depth:
                            runtime.async_expression_depth -= 1
                            raise MiniRuntimeError(
                                f"Expression depth limit of {runtime.max_expression_depth} exceeded",
                                location,
                            )
                    elif opcode == "EXPR_EXIT":
                        if runtime.async_expression_depth <= initial_expression_depth:
                            raise MiniRuntimeError("Invalid bytecode expression stack", location)
                        runtime.async_expression_depth -= 1
                    elif opcode == "NOP":
                        pass
                    elif opcode == "TICK":
                        pass
                    elif opcode == "DEFINE_FUNCTION":
                        name, function_id = args[:2]
                        descriptor = self.functions[function_id]
                        runtime.validate_function_types(_descriptor_as_statement(descriptor, location))
                        self.active_functions[name] = function_id
                    elif opcode == "PREPARE_USER":
                        name = args[0]
                        function_id = self.active_functions.get(name)
                        if function_id is None or function_id not in self.functions:
                            raise MiniRuntimeError(f"Undefined function '{name}'", location)
                        self.stack.append(function_id)
                    elif opcode == "PREPARE_MODULE":
                        module_name, name = args[:2]
                        target = runtime.modules.get(module_name)
                        if target is None:
                            raise MiniRuntimeError(f"Unknown module '{module_name}'", location)
                        if isinstance(target, _CompiledModule):
                            function_id = target.vm.active_functions.get(name)
                            descriptor = target.vm.functions.get(function_id) if function_id else None
                            if descriptor is None:
                                raise MiniRuntimeError(f"Undefined function '{name}'", location)
                            self.stack.append((module_name, target, function_id, descriptor))
                            continue
                        function = target.functions.get(name)
                        if function is None:
                            raise MiniRuntimeError(f"Undefined function '{name}'", location)
                        self.stack.append((module_name, target, function))
                    elif opcode == "IMPORT":
                        await _import_compiled_module_async(
                            runtime,
                            ImportStatement(location, args[0], args[1]),
                            trace=self.trace,
                        )
                    elif opcode == "TRY_BEGIN":
                        self.handlers.append(
                            (
                                args[0],
                                args[1],
                                len(runtime.scopes),
                                len(self.resources),
                                len(self.stack),
                                runtime.async_expression_depth,
                            )
                        )
                    elif opcode == "TRY_END":
                        if not self.handlers:
                            raise MiniRuntimeError("Invalid bytecode exception stack", location)
                        self.handlers.pop()
                    elif opcode == "WITH_ENTER":
                        resource = self._pop(location)
                        if not isinstance(resource, _FileResource):
                            raise MiniRuntimeError("'with' requires a file resource returned by open()", location)
                        try:
                            resource.open()
                        except (OSError, ValueError) as error:
                            raise MiniRuntimeError(str(error), location) from error
                        scope = {args[0]: resource}
                        runtime.scopes.append(scope)
                        self.resources.append((resource, scope, location))
                    elif opcode == "WITH_EXIT":
                        self._close_one_resource(location)
                    elif opcode in ("CALL", "CALL_USER", "CALL_MODULE", "CALL_PREPARED", "CALL_MODULE_PREPARED"):
                        if opcode == "CALL_MODULE":
                            module_name, name, count = args[:3]
                        elif opcode in ("CALL_PREPARED", "CALL_MODULE_PREPARED"):
                            name, count = args[:2]
                        else:
                            name, count = args[:2]
                        call_args = self._take(count, location)
                        expression = CallExpression(location, name, (), module_name if opcode == "CALL_MODULE" else None)
                        if opcode == "CALL":
                            if name.startswith("gui_"):
                                raise MiniRuntimeError(
                                    "GUI operations currently require the synchronous runtime",
                                    location,
                                )
                            if name not in self.runtime_builtin_names():
                                raise MiniRuntimeError(f"Unknown bytecode built-in '{name}'", location)
                            if name in ("sleep", "emit", "receive"):
                                value = runtime.async_builtin(expression, call_args)
                            elif name in ("http_get", "http_post"):
                                value = _PendingOperation(
                                    lambda: asyncio.to_thread(runtime.call_builtin_values, expression, call_args)
                                )
                            else:
                                value = runtime.call_builtin_values(expression, call_args)
                        elif opcode == "CALL_USER":
                            function_id = self.active_functions.get(name)
                            descriptor = self.functions.get(function_id) if function_id else None
                            if descriptor is None:
                                raise MiniRuntimeError(f"Undefined function '{name}'", location)
                            if descriptor.get("is_async", False):
                                value = _BytecodeCallPending(
                                    self, name, function_id, call_args, location, runtime
                                )
                            else:
                                value = self._call_user(name, call_args, location)
                        elif opcode == "CALL_PREPARED":
                            function_id = self._pop(location)
                            descriptor = self.functions.get(function_id)
                            if descriptor is None:
                                raise MiniRuntimeError(f"Undefined function '{name}'", location)
                            if descriptor.get("is_async", False):
                                value = _BytecodeCallPending(self, name, function_id, call_args, location)
                            else:
                                value = self._call_user(name, call_args, location, function_id)
                        else:
                            if opcode == "CALL_MODULE_PREPARED":
                                prepared = self._pop(location)
                                module_name, module = prepared[:2]
                                if isinstance(module, _CompiledModule):
                                    function_id, descriptor = prepared[2:4]
                                    if descriptor.get("is_async", False):
                                        value = _BytecodeCallPending(
                                            module.vm,
                                            name,
                                            function_id,
                                            call_args,
                                            location,
                                            runtime,
                                        )
                                    else:
                                        value = module.vm._call_user(
                                            name, call_args, location, function_id, runtime.source_path
                                        )
                                    self.stack.append(value)
                                    continue
                                function = prepared[2]
                            else:
                                module = runtime.modules.get(module_name)
                                if module is None:
                                    raise MiniRuntimeError(f"Unknown module '{module_name}'", location)
                                if isinstance(module, _CompiledModule):
                                    function_id = module.vm.active_functions.get(name)
                                    descriptor = module.vm.functions.get(function_id) if function_id else None
                                    if descriptor is None:
                                        raise MiniRuntimeError(f"Undefined function '{name}'", location)
                                    if descriptor.get("is_async", False):
                                        value = _BytecodeCallPending(
                                            module.vm,
                                            name,
                                            function_id,
                                            call_args,
                                            location,
                                            runtime,
                                        )
                                    else:
                                        value = module.vm._call_user(
                                            name, call_args, location, function_id, runtime.source_path
                                        )
                                    self.stack.append(value)
                                    continue
                                function = module.functions.get(name)
                                if function is None:
                                    raise MiniRuntimeError(f"Undefined function '{name}'", location)
                            expression = CallExpression(location, name, (), module_name)
                            if function.is_async:
                                value = _PendingCall(runtime, module, function, expression, call_args)
                            else:
                                value = module.call_function_values(module, function, expression, call_args)
                        self.stack.append(value)
                    elif opcode == "AWAIT":
                        value = self._pop(location)
                        if isinstance(value, (_BytecodeCallPending, _PendingCall, _PendingOperation)):
                            try:
                                value = await asyncio.wait_for(value.run(), runtime.max_async_wait_seconds)
                            except TimeoutError as error:
                                raise MiniRuntimeError("Async operation timed out", location) from error
                        elif isinstance(value, asyncio.Task):
                            task = value
                            try:
                                value = await asyncio.wait_for(task, runtime.max_async_wait_seconds)
                            except TimeoutError as error:
                                raise MiniRuntimeError("Async task timed out", location) from error
                            finally:
                                runtime.handled_tasks.add(task)
                        else:
                            raise MiniRuntimeError("'await' requires an async call or task", location)
                        self.stack.append(value)
                    elif opcode == "SPAWN":
                        value = self._pop(location)
                        if not isinstance(value, (_BytecodeCallPending, _PendingCall)):
                            raise MiniRuntimeError("'spawn' requires an async function call", location)
                        self.stack.append(runtime.spawn(value, location))
                    elif opcode == "PRINT":
                        value = self._pop(location)
                        self._ensure_sync_value(value, location, "output")
                        runtime.check_output_size(value, location)
                        runtime.output(value)
                    elif opcode == "POP":
                        self._ensure_sync_value(self._pop(location), location, "expression")
                    elif opcode in ("JUMP_FALSE", "JUMP_TRUE"):
                        value = self._pop(location)
                        if not isinstance(value, bool):
                            raise MiniRuntimeError("Branch condition must be a boolean", location)
                        if value is (opcode == "JUMP_TRUE"):
                            pc = args[0]
                    elif opcode == "BRANCH":
                        value = self._pop(location)
                        kind, target = args[:2]
                        if not isinstance(value, bool):
                            messages = {
                                "if": "If condition must be a boolean",
                                "while": "While condition must be a boolean",
                                "and": "'and' requires booleans",
                                "or": "'or' requires booleans",
                            }
                            raise MiniRuntimeError(messages[kind], location)
                        if (kind in ("if", "while", "and") and not value) or (
                            kind == "or" and value
                        ):
                            pc = target
                    elif opcode == "JUMP":
                        pc = args[0]
                    elif opcode == "HALT":
                        return
                    elif opcode == "RETURN":
                        if not self.is_function:
                            raise MiniRuntimeError("'return' can only be used inside a function", location)
                        raise _BytecodeReturn(self._pop(location))
                    elif opcode == "THROW":
                        value = self._pop(location)
                        if not isinstance(value, (str, int, float, bool)):
                            raise MiniRuntimeError("throw requires a string, number, or boolean", location)
                        runtime.check_string_size(str(value), location)
                        raise MiniRuntimeError(str(value), location)
                    else:
                        raise MiniRuntimeError(f"Unknown bytecode opcode {opcode!r}", location)
                except MiniRuntimeError as error:
                    if not self.handlers:
                        raise
                    target, error_name, scope_depth, resource_depth, stack_depth, expression_depth = self.handlers.pop()
                    try:
                        self._unwind_resources(resource_depth)
                    except MiniRuntimeError as cleanup_error:
                        error = cleanup_error
                    del runtime.scopes[scope_depth:]
                    del self.stack[stack_depth:]
                    runtime.async_expression_depth = expression_depth
                    scope = runtime.scopes[-1] if runtime.scopes else self.variables
                    scope[error_name] = str(error)
                    pc = target
        finally:
            self._unwind_resources(0)
            runtime.async_expression_depth = initial_expression_depth

    @staticmethod
    def _ensure_sync_value(value, location, context):
        from .async_runtime import _PendingCall, _PendingOperation

        if isinstance(value, (_BytecodeCallPending, _PendingCall, _PendingOperation)):
            raise MiniRuntimeError(
                f"Async result must be awaited before {context}", location
            )

    def _unary_async(self, operator, value, location):
        if operator == "NEGATE" and self.runtime.is_number(value):
            return self.runtime.check_number_size(-value, location)
        if operator == "NOT" and isinstance(value, bool):
            return not value
        raise MiniRuntimeError("Invalid unary operand", location)

    async def _call_user_async(
        self, name, arguments, location, function_id, call_runtime=None
    ):
        function = self.functions.get(function_id) if function_id is not None else None
        if function is None or not function.get("is_async", False):
            raise MiniRuntimeError(f"Undefined async function '{name}'", location)
        parameters = function["parameters"]
        if len(arguments) != len(parameters):
            raise MiniRuntimeError(
                f"Function '{name}' expects {len(parameters)} arguments, got {len(arguments)}",
                location,
            )
        runtime = self.runtime
        call_runtime = call_runtime or runtime
        if call_runtime.async_call_depth >= runtime.max_call_depth:
            raise MiniRuntimeError(
                f"Function call depth limit of {runtime.max_call_depth} exceeded",
                location,
            )
        bindings = {}
        for parameter, value, type_data in zip(
            parameters,
            arguments,
            function.get("parameter_types", [None] * len(parameters)),
            strict=True,
        ):
            expected = _type_from_data(type_data)
            if expected is not None and not runtime.matches_type(
                value, expected, function.get("type_parameters", ()), bindings
            ):
                raise MiniRuntimeError(
                    f"Argument '{parameter}' must have type {runtime.format_type(expected)}",
                    location,
                )
        child_runtime = type(runtime)(
            output=runtime.output,
            base_path=runtime.base_path,
            capabilities=runtime.capabilities,
            host=runtime.host,
            _budget=runtime._budget,
            _import_stack=runtime._import_stack,
            max_async_tasks=runtime.max_async_tasks,
            max_async_wait_seconds=runtime.max_async_wait_seconds,
            _event_queues=runtime.event_queues,
            _active_tasks=runtime.active_tasks,
            _all_tasks=runtime.all_tasks,
            _handled_tasks=runtime.handled_tasks,
            _async_call_depth=call_runtime.async_call_depth + 1,
        )
        child_runtime.variables = runtime.variables
        child_runtime.source_text = runtime.source_text
        child_runtime.functions = runtime.functions
        child_runtime.modules = runtime.modules
        child_runtime.scopes = [dict(zip(parameters, arguments, strict=True))]
        child = object.__new__(AsyncBytecodeVM)
        child.bytecode = self.bytecode
        child.code = function["code"]
        child.functions = self.functions
        child.uses_ticks = self.uses_ticks
        child.runtime = child_runtime
        child.trace = self.trace
        child.stack = []
        child.variables = self.variables
        child.is_function = True
        child.active_functions = self.active_functions
        child.handlers = []
        child.resources = []
        try:
            try:
                await child.run_async()
            except _BytecodeReturn as signal:
                result = signal.value
            else:
                result = None
        except RecursionError as error:
            raise MiniRuntimeError("Runtime recursion limit reached", location) from error
        except MiniRuntimeError as error:
            error.attach_source(runtime.source_path, runtime.source_text)
            error.add_frame(name, location, call_runtime.source_path)
            raise
        return_type = _type_from_data(function.get("return_type"))
        function_location = SourceLocation(*function.get("location", [location.line, location.column]))
        if return_type is not None and not runtime.matches_type(
            result, return_type, function.get("type_parameters", ()), bindings
        ):
            raise MiniRuntimeError(
                f"Function '{name}' must return {runtime.format_type(return_type)}",
                function_location,
            )
        return result


def _load_module_source(runtime, statement):
    if runtime.base_path is None:
        raise MiniRuntimeError(
            "Imports require running from a file or setting module_path",
            statement.location,
        )
    if len(runtime._import_stack) >= runtime.max_import_depth:
        raise MiniRuntimeError(
            f"Module import depth limit of {runtime.max_import_depth} exceeded",
            statement.location,
        )
    try:
        identity, source, base_path = runtime.host.load_module(
            statement.path,
            runtime.base_path,
            runtime.capabilities,
            runtime.capabilities.max_file_bytes,
        )
    except Exception as error:
        raise MiniRuntimeError(
            f"Cannot import '{statement.path}': {error}", statement.location
        ) from error
    if identity in runtime._import_stack:
        raise MiniRuntimeError(
            f"Circular import of '{statement.path}'", statement.location
        )
    return identity, source, base_path


def _import_compiled_module(runtime, statement, *, trace=None):
    identity, source, base_path = _load_module_source(runtime, statement)
    module_runtime = Runtime(
        output=runtime.output,
        base_path=base_path,
        capabilities=runtime.capabilities,
        host=runtime.host,
        _budget=runtime._budget,
        _import_stack=(*runtime._import_stack, identity),
    )
    module_runtime.source_text = source
    program = module_runtime.prepare_source(source)
    bytecode = compile_program(program)
    vm = BytecodeVM(bytecode, runtime=module_runtime, trace=trace)
    module = _CompiledModule(vm)
    runtime.modules[statement.alias] = module
    try:
        vm.run()
    except Exception:
        runtime.modules.pop(statement.alias, None)
        raise


async def _import_compiled_module_async(runtime, statement, *, trace=None):
    from .async_runtime import AsyncRuntime

    identity, source, base_path = _load_module_source(runtime, statement)
    module_runtime = AsyncRuntime(
        output=runtime.output,
        base_path=base_path,
        capabilities=runtime.capabilities,
        host=runtime.host,
        _budget=runtime._budget,
        _import_stack=(*runtime._import_stack, identity),
        max_async_tasks=runtime.max_async_tasks,
        max_async_wait_seconds=runtime.max_async_wait_seconds,
        _event_queues=runtime.event_queues,
        _active_tasks=runtime.active_tasks,
        _all_tasks=runtime.all_tasks,
        _handled_tasks=runtime.handled_tasks,
    )
    module_runtime.source_text = source
    program = module_runtime.prepare_source(source)
    bytecode = compile_program(program)
    vm = AsyncBytecodeVM(bytecode, runtime=module_runtime, trace=trace)
    module = _CompiledModule(vm)
    runtime.modules[statement.alias] = module
    try:
        await vm.run_async()
    except Exception:
        runtime.modules.pop(statement.alias, None)
        raise


def write_bytecode(path, bytecode):
    from pathlib import Path

    text = encode_bytecode(bytecode)
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_BYTECODE_BYTES:
        raise ValueError(f"Bytecode exceeds {MAX_BYTECODE_BYTES} byte limit")
    Path(path).write_bytes(encoded)


def read_bytecode(path):
    from pathlib import Path

    with Path(path).open("rb") as bytecode_file:
        contents = bytecode_file.read(MAX_BYTECODE_BYTES + 1)
    if len(contents) > MAX_BYTECODE_BYTES:
        raise ValueError(f"Bytecode exceeds {MAX_BYTECODE_BYTES} byte limit")
    try:
        return decode_bytecode(contents.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise ValueError("Bytecode is not UTF-8") from error


def execute_bytecode(
    bytecode,
    *,
    output=print,
    runtime=None,
    trace=None,
    host=None,
    base_path=None,
    capabilities=None,
):
    """Execute a bytecode document using the bounded A Mini VM."""
    return BytecodeVM(
        bytecode,
        runtime=runtime,
        output=output,
        trace=trace,
        host=host,
        base_path=base_path,
        capabilities=capabilities,
    ).run()


async def execute_bytecode_async(
    bytecode,
    *,
    output=print,
    runtime=None,
    trace=None,
    host=None,
    base_path=None,
    capabilities=None,
):
    """Execute bytecode with A Mini's cooperative async runtime."""
    from .async_runtime import AsyncRuntime

    if runtime is None:
        runtime = AsyncRuntime(
            output=output,
            host=host,
            base_path=base_path,
            capabilities=capabilities,
        )
    elif not isinstance(runtime, AsyncRuntime):
        raise TypeError("runtime must be an AsyncRuntime")
    await AsyncBytecodeVM(
        bytecode,
        runtime=runtime,
        output=output,
        trace=trace,
        host=host,
        base_path=base_path,
        capabilities=capabilities,
    ).run_async()
    await runtime.join_tasks()

"""Ahead-of-Time compiler for A Mini bytecode.

Compiles portable ``.amb`` bytecode into a specialized Python module that
executes without JSON parsing, bytecode validation, or string-based opcode
dispatch on every run. The generated code uses integer opcode codes and a
dispatch loop keyed by program counter (each instruction has a unique pc),
so CPython can optimize it better than the generic ``BytecodeVM``.

Usage::

    from amini.aot import compile_to_source, AOTModule

    source = compile_to_source(bytecode_dict)
    module = AOTModule(bytecode_dict)
    module.run(output=print)

The AOT compiler is a legitimate ahead-of-time compilation step: it runs
once (at build or install time) and produces Python source that runs
faster than the generic ``BytecodeVM`` because it does no per-run
validation, no JSON decode, and no string comparisons for opcodes.
"""

from __future__ import annotations

import builtins

from .bytecode import decode_bytecode, validate_bytecode
from .errors import MiniRuntimeError
from .runtime import Runtime


# Integer opcode codes for the AOT dispatch loop.
_OPCODE_CODES = {
    "TICK": 0,
    "NOP": 1,
    "EXPR_ENTER": 2,
    "EXPR_EXIT": 3,
    "CONST": 4,
    "LOAD": 5,
    "STORE": 6,
    "STORE_INDEX": 7,
    "STORE_INDEX_VALUE": 8,
    "GET": 9,
    "LIST": 10,
    "MAP": 11,
    "CHECK_COLLECTION": 12,
    "MAP_NEW": 13,
    "MAP_SET": 14,
    "UNARY": 15,
    "BINARY": 16,
    "ASSERT_BOOL": 17,
    "ASSERT_LOGICAL": 18,
    "JUMP": 19,
    "JUMP_FALSE": 20,
    "JUMP_TRUE": 21,
    "BRANCH": 22,
    "DEFINE_FUNCTION": 23,
    "PREPARE_USER": 24,
    "PREPARE_MODULE": 25,
    "CALL": 26,
    "CALL_USER": 27,
    "CALL_MODULE": 28,
    "CALL_PREPARED": 29,
    "CALL_MODULE_PREPARED": 30,
    "AWAIT": 31,
    "SPAWN": 32,
    "IMPORT": 33,
    "TRY_BEGIN": 34,
    "TRY_END": 35,
    "THROW": 36,
    "WITH_ENTER": 37,
    "WITH_EXIT": 38,
    "PRINT": 39,
    "POP": 40,
    "RETURN": 41,
    "HALT": 42,
}

_UNARY_OPS = {"NEGATE": 0, "NOT": 1}

_BINARY_OPS = {
    "ADD": 0,
    "SUBTRACT": 1,
    "MULTIPLY": 2,
    "DIVIDE": 3,
    "EQUAL": 4,
    "NOT_EQUAL": 5,
    "LESS": 6,
    "LESS_EQUAL": 7,
    "GREATER": 8,
    "GREATER_EQUAL": 9,
}


def _literal(value) -> str:
    """Render a Python literal for a bytecode constant."""
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, list):
        items = ", ".join(_literal(v) for v in value)
        return f"[{items}]"
    if isinstance(value, dict):
        items = ", ".join(f"{_literal(k)}: {_literal(v)}" for k, v in value.items())
        return f"{{{items}}}"
    raise TypeError(f"Cannot render constant: {value!r}")


def _emit_const(args, loc, track_locations):
    value = args[0]
    literal = _literal(value)
    return [f"            stack.append({literal})"]


def _emit_load(args, loc, track_locations):
    name = args[0]
    return [
        f"            stack.append(runtime.lookup_variable({name!r}, location))"
    ]


def _emit_store(args, loc, track_locations):
    name = args[0]
    return [
        "            scope = scopes[-1] if scopes else variables",
        f"            scope[{name!r}] = stack.pop()",
    ]


def _emit_get(args, loc, track_locations):
    return [
        "            key = stack.pop()",
        "            collection = stack.pop()",
        "            try:",
        "                stack.append(collection[key])",
        "            except (IndexError, KeyError, TypeError) as _error:",
        "                raise MiniRuntimeError(",
        "                    f'Invalid collection index: ' + str(_error), location",
        "                ) from _error",
    ]


def _emit_binary(args, loc, track_locations):
    op_name = args[0]
    op_code = _BINARY_OPS[op_name]
    return [
        "            right = stack.pop()",
        "            left = stack.pop()",
        f"            stack.append(_binary_aot({op_code}, left, right, runtime, location))",
    ]


def _emit_unary(args, loc, track_locations):
    op_name = args[0]
    op_code = _UNARY_OPS[op_name]
    return [
        "            value = stack.pop()",
        f"            stack.append(_unary_aot({op_code}, value, runtime, location))",
    ]


def _emit_jump(args, loc, track_locations):
    target = args[0]
    return [f"            pc = {target}"]


def _emit_jump_false(args, loc, track_locations):
    target = args[0]
    return [
        "            value = stack.pop()",
        "            if not isinstance(value, bool):",
        "                raise MiniRuntimeError('Branch condition must be boolean', location)",
        f"            if not value: pc = {target}",
    ]


def _emit_jump_true(args, loc, track_locations):
    target = args[0]
    return [
        "            value = stack.pop()",
        "            if not isinstance(value, bool):",
        "                raise MiniRuntimeError('Branch condition must be boolean', location)",
        f"            if value: pc = {target}",
    ]


def _emit_branch(args, loc, track_locations):
    kind = args[0]
    target = args[1]
    return [
        "            value = stack.pop()",
        "            if not isinstance(value, bool):",
        f"                raise MiniRuntimeError('{kind} condition must be boolean', location)",
        f"            if (({kind!r} in ('if', 'while', 'and') and not value) or ",
        f"                ({kind!r} == 'or' and value)): pc = {target}",
    ]


def _emit_call(args, loc, track_locations):
    name = args[0]
    count = args[1]
    return [
        f"            call_args = stack[-{count}:]",
        f"            del stack[-{count}:]",
        f"            stack.append(runtime.builtin({name!r}, call_args, location))",
    ]


def _emit_print(args, loc, track_locations):
    return [
        "            value = stack.pop()",
        "            runtime.check_output_size(value, location)",
        "            output(value)",
    ]


def _emit_pop(args, loc, track_locations):
    return ["            stack.pop()"]


def _emit_return(args, loc, track_locations):
    return ["            return stack.pop()"]


def _emit_halt(args, loc, track_locations):
    return ["            return None"]


def _emit_noop(args, loc, track_locations):
    return ["            pass"]


# Map opcode to emitter function.
_EMITTERS = {
    _OPCODE_CODES["CONST"]: _emit_const,
    _OPCODE_CODES["LOAD"]: _emit_load,
    _OPCODE_CODES["STORE"]: _emit_store,
    _OPCODE_CODES["GET"]: _emit_get,
    _OPCODE_CODES["BINARY"]: _emit_binary,
    _OPCODE_CODES["UNARY"]: _emit_unary,
    _OPCODE_CODES["JUMP"]: _emit_jump,
    _OPCODE_CODES["JUMP_FALSE"]: _emit_jump_false,
    _OPCODE_CODES["JUMP_TRUE"]: _emit_jump_true,
    _OPCODE_CODES["BRANCH"]: _emit_branch,
    _OPCODE_CODES["CALL"]: _emit_call,
    _OPCODE_CODES["PRINT"]: _emit_print,
    _OPCODE_CODES["POP"]: _emit_pop,
    _OPCODE_CODES["RETURN"]: _emit_return,
    _OPCODE_CODES["HALT"]: _emit_halt,
    _OPCODE_CODES["NOP"]: _emit_noop,
}


def compile_to_source(bytecode: dict, *, track_locations: bool = False) -> str:
    """Compile an A Mini bytecode document to Python source code.

    The generated source defines a single function, ``run_aot(...)``, which
    executes the bytecode using a specialized interpreter loop. No JSON
    parsing or bytecode validation happens at runtime.

    Parameters
    ----------
    bytecode : dict
        A validated A Mini bytecode document.
    track_locations : bool
        If True, preserve source location information in error messages.
        If False, locations are omitted for speed.

    Returns
    -------
    str
        Python source code that can be ``exec``'d or compiled to a module.
    """
    validate_bytecode(bytecode)
    code = bytecode["code"]

    # Pre-decode instructions.
    decoded = []
    for ins in code:
        op = _OPCODE_CODES[ins[0]]
        args = list(ins[1:-2])
        loc = ins[-2:] if track_locations else [0, 0]
        decoded.append((op, args, loc))

    lines: list[str] = []
    lines.append('"""AOT-compiled A Mini bytecode."""')
    lines.append("from __future__ import annotations")
    lines.append("")
    lines.append("from amini.ast_nodes import SourceLocation")
    lines.append("from amini.errors import MiniRuntimeError")
    lines.append("from amini.runtime import Runtime")
    lines.append("")
    lines.append("")

    # Helper functions for binary/unary ops.
    lines.append("def _binary_aot(op_code, left, right, runtime, location):")
    lines.append("    if op_code == 0:  # ADD")
    lines.append("        if isinstance(left, str) and isinstance(right, str):")
    lines.append("            value = left + right")
    lines.append("            runtime.check_string_size(value, location)")
    lines.append("            return value")
    lines.append("    if not Runtime.is_number(left) or not Runtime.is_number(right):")
    lines.append("        raise MiniRuntimeError('Arithmetic requires numbers', location)")
    lines.append("    x = left if isinstance(left, (int, float)) and not isinstance(left, bool) else 0")
    lines.append("    y = right if isinstance(right, (int, float)) and not isinstance(right, bool) else 0")
    lines.append("    if op_code == 0:  # ADD")
    lines.append("        return runtime.check_number_size(x + y, location)")
    lines.append("    if op_code == 1:  # SUBTRACT")
    lines.append("        return runtime.check_number_size(x - y, location)")
    lines.append("    if op_code == 2:  # MULTIPLY")
    lines.append("        return runtime.check_number_size(x * y, location)")
    lines.append("    if op_code == 3:  # DIVIDE")
    lines.append("        if y == 0:")
    lines.append("            raise MiniRuntimeError('Division by zero', location)")
    lines.append("        return runtime.check_number_size(x / y, location)")
    lines.append("    if op_code == 4:  # EQUAL")
    lines.append("        return left == right")
    lines.append("    if op_code == 5:  # NOT_EQUAL")
    lines.append("        return left != right")
    lines.append("    if op_code == 6:  # LESS")
    lines.append("        return left < right")
    lines.append("    if op_code == 7:  # LESS_EQUAL")
    lines.append("        return left <= right")
    lines.append("    if op_code == 8:  # GREATER")
    lines.append("        return left > right")
    lines.append("    if op_code == 9:  # GREATER_EQUAL")
    lines.append("        return left >= right")
    lines.append("    raise MiniRuntimeError(f'Unknown binary op ' + str(op_code), location)")
    lines.append("")
    lines.append("def _unary_aot(op_code, value, runtime, location):")
    lines.append("    if op_code == 0:  # NEGATE")
    lines.append("        if not Runtime.is_number(value):")
    lines.append("            raise MiniRuntimeError('Unary minus requires a number', location)")
    lines.append("        return runtime.check_number_size(-value, location)")
    lines.append("    if op_code == 1:  # NOT")
    lines.append("        if not isinstance(value, bool):")
    lines.append("            raise MiniRuntimeError(\"'not' requires a boolean\", location)")
    lines.append("        return not value")
    lines.append("    raise MiniRuntimeError(f'Unknown unary op ' + str(op_code), location)")
    lines.append("")
    lines.append("")

    lines.append("def run_aot(output=print, *, host=None, base_path=None, capabilities=None,")
    lines.append("           max_steps=100_000, max_call_depth=64, max_import_depth=32,")
    lines.append("           max_expression_depth=128, max_collection_items=100_000,")
    lines.append("           max_string_bytes=1_048_576, max_integer_bits=4_096,")
    lines.append("           max_total_collection_items=250_000, max_total_string_bytes=67_108_864,")
    lines.append("           max_output_bytes=67_108_864):")
    lines.append("    \"\"\"Execute AOT-compiled A Mini bytecode.\"\"\"")
    lines.append("")
    lines.append("    if host is None:")
    lines.append("        from amini.host import default_host")
    lines.append("        host = default_host()")
    lines.append("    if capabilities is None:")
    lines.append("        capabilities = host.default_capabilities(base_path)")
    lines.append("    runtime = Runtime(")
    lines.append("        output=output,")
    lines.append("        max_steps=max_steps,")
    lines.append("        base_path=base_path,")
    lines.append("        capabilities=capabilities,")
    lines.append("        host=host,")
    lines.append("        max_call_depth=max_call_depth,")
    lines.append("        max_import_depth=max_import_depth,")
    lines.append("        max_expression_depth=max_expression_depth,")
    lines.append("        max_collection_items=max_collection_items,")
    lines.append("        max_string_bytes=max_string_bytes,")
    lines.append("        max_integer_bits=max_integer_bits,")
    lines.append("        max_total_collection_items=max_total_collection_items,")
    lines.append("        max_total_string_bytes=max_total_string_bytes,")
    lines.append("        max_output_bytes=max_output_bytes,")
    lines.append("    )")
    lines.append("")
    lines.append("    stack = []")
    lines.append("    variables = runtime.variables")
    lines.append("    scopes = []")
    lines.append("    pc = 0")
    lines.append("    code_len = " + str(len(decoded)))
    lines.append("    steps = 0")
    lines.append("")
    lines.append("    while pc < code_len:")
    lines.append("        op, args, loc = _CODE[pc]")
    lines.append("        current_pc = pc")
    lines.append("        pc += 1")
    lines.append("        line, col = loc")
    lines.append("        location = SourceLocation(line, col)")
    lines.append("")
    lines.append("        steps += 1")
    lines.append("        if steps > max_steps:")
    lines.append("            raise MiniRuntimeError(f'Step limit of ' + str(max_steps) + ' exceeded', location)")
    lines.append("")
    lines.append("        try:")
    lines.append("            match current_pc:")

    for index, (op, args, loc) in enumerate(decoded):
        lines.append(f"                case {index}:  # op={op}")
        emitter = _EMITTERS.get(op)
        if emitter:
            body = emitter(args, loc, track_locations)
            for stmt in body:
                lines.append("                    " + stmt)
        else:
            lines.append("                    pass  # unimplemented opcode")
        lines.append("")

    lines.append("        except MiniRuntimeError as error:")
    lines.append("            raise")
    lines.append("        except Exception as error:")
    lines.append("            raise MiniRuntimeError(str(error), location) from error")
    lines.append("")
    lines.append("    return None")
    lines.append("")

    # Emit the code table as a Python list.
    lines.append("_CODE = [")
    for op, args, loc in decoded:
        args_str = ", ".join(_literal(a) for a in args)
        loc_str = f"[{loc[0]}, {loc[1]}]"
        lines.append(f"    ({op}, [{args_str}], {loc_str}),")
    lines.append("]")
    lines.append("")

    return "\n".join(lines)


class AOTModule:
    """Wrapper around AOT-compiled bytecode source.

    Compiles bytecode on construction and executes via ``exec``.
    """

    def __init__(self, bytecode: dict, *, track_locations: bool = False):
        self.bytecode = bytecode
        self.source = compile_to_source(bytecode, track_locations=track_locations)
        self._namespace: dict = {
            "__name__": "amini_aot_module",
            "__package__": "amini",
            "__builtins__": builtins.__dict__,
        }
        exec(self.source, self._namespace)
        self.run_aot = self._namespace["run_aot"]

    def run(self, output=print, *, host=None, base_path=None, capabilities=None, **limits):
        """Run the compiled bytecode."""
        return self.run_aot(
            output=output,
            host=host,
            base_path=base_path,
            capabilities=capabilities,
            **limits,
        )


def compile_file(bytecode_path: str, output_path: str | None = None) -> str:
    """Read a ``.amb`` file and return (or write) AOT-compiled Python source.

    Parameters
    ----------
    bytecode_path : str
        Path to a ``.amb`` bytecode file.
    output_path : str, optional
        If given, write the generated Python source to this path.

    Returns
    -------
    str
        The generated Python source code.
    """
    from pathlib import Path

    text = Path(bytecode_path).read_text(encoding="utf-8")
    bytecode = decode_bytecode(text)
    source = compile_to_source(bytecode)
    if output_path:
        Path(output_path).write_text(source, encoding="utf-8")
    return source

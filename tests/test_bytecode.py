import json
from pathlib import Path

import pytest

from amini import BytecodeVM, compile_source, disassemble, execute_bytecode
from amini.bytecode import decode_bytecode, encode_bytecode, optimize_bytecode
from amini.capabilities import Capabilities
from amini.errors import MiniRuntimeError
from amini.runtime import Runtime


def test_bytecode_compiles_functions_loops_collections_and_short_circuit():
    source = """function twice(value)
    return value * 2
end
set values to [1, 2, 3]
set count to 0
while count is less than length(values)
    say twice(values[count])
    set count to count + 1
end
say false and (1 / 0 is equal to 1)
"""
    output = []
    execute_bytecode(compile_source(source), output=output.append)
    assert output == [2, 4, 6, False]


def test_bytecode_optimizer_folds_constants_without_moving_jumps():
    source = "set count to 0\nif 1 + 2 is equal to 3\n    say 4 * 5\nend\n"
    plain = compile_source(source, optimize=False)
    optimized = optimize_bytecode(plain)
    assert len(plain["code"]) == len(optimized["code"])
    assert any(instruction[0] == "NOP" for instruction in optimized["code"])
    output = []
    execute_bytecode(optimized, output=output.append)
    assert output == [20]


def test_bytecode_round_trip_and_disassembly():
    bytecode = compile_source("say 2 + 3")
    decoded = decode_bytecode(encode_bytecode(bytecode))
    assert decoded == bytecode
    assert "HALT" in disassemble(decoded)
    output = []
    BytecodeVM(decoded, output=output.append).run()
    assert output == [5]


def test_bytecode_rejects_invalid_jumps_and_unsupported_source():
    with pytest.raises(ValueError, match="jump target"):
        decode_bytecode(
            json.dumps(
                {
                    "format": "amini-bytecode",
                    "version": 1,
                    "code": [["JUMP", 10, 1, 1]],
                }
            )
        )
    imported = compile_source('import "x.mini" as x')
    assert any(instruction[0] == "IMPORT" for instruction in imported["code"])

    root_return = {
        "format": "amini-bytecode",
        "version": 1,
        "code": [["CONST", 1, 1, 1], ["RETURN", 1, 1]],
    }
    with pytest.raises(MiniRuntimeError, match="inside a function"):
        execute_bytecode(root_return, output=lambda _: None)


def _compile_with_a_mini(source_text, monkeypatch):
    compiler_path = Path(__file__).parents[1] / "selfhost" / "compiler.mini"
    compiler_source = compiler_path.read_text(encoding="utf-8")
    compiler_bytecode = compile_source(compiler_source)
    monkeypatch.setenv("AMINI_SOURCE", source_text)
    output = []
    runtime = Runtime(
        output=output.append,
        capabilities=Capabilities(environment_names=("AMINI_SOURCE",)),
    )
    BytecodeVM(compiler_bytecode, runtime=runtime).run()
    return decode_bytecode(output[0])


def test_a_mini_authored_stage_compiler_generates_executable_bytecode(monkeypatch):
    generated = _compile_with_a_mini("say -7", monkeypatch)
    result = []
    execute_bytecode(generated, output=result.append)
    assert result == [-7]

    generated = _compile_with_a_mini("say 6 * 7", monkeypatch)
    result = []
    execute_bytecode(generated, output=result.append)
    assert result == [42]


def test_stage_compiler_supports_precedence_and_variables(monkeypatch):
    generated = _compile_with_a_mini("let x be 3\nprint (x + 1) * 6", monkeypatch)
    result = []
    execute_bytecode(generated, output=result.append)
    assert result == [24]


def test_stage_compiler_rejects_unsupported_statements(monkeypatch):
    with pytest.raises(MiniRuntimeError, match="Unknown statement"):
        _compile_with_a_mini("repeat true", monkeypatch)


def test_stage_compiler_handles_control_flow(monkeypatch):
    generated = _compile_with_a_mini(
        "let n be 0\nwhile n is less than 3\nprint n\nlet n be n + 1\nfinish",
        monkeypatch,
    )
    result = []
    execute_bytecode(generated, output=result.append)
    assert result == [0, 1, 2]


def test_selfhost_folding_preserves_short_circuit_targets(monkeypatch):
    generated = _compile_with_a_mini(
        "say (true and true) is equal to false\nsay (false or false) is equal to true",
        monkeypatch,
    )
    output = []
    execute_bytecode(generated, output=output.append)
    assert output == [False, False]


def test_selfhost_folds_constants_and_compiles_functions(monkeypatch):
    generated = _compile_with_a_mini(
        '''function identity<T>(value: T) -> T
    return value
end
say identity(2 + 3 * 4)
''',
        monkeypatch,
    )
    output = []
    execute_bytecode(generated, output=output.append)
    assert output == [14]
    assert any(ins[0] == "CONST" and ins[1] == 14 for ins in generated["code"])

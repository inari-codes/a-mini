import asyncio
import json
from pathlib import Path

import pytest

from amini import compile_source, execute_bytecode, run, run_async, run_file
from amini.cli import main
from amini.formatter import format_source
from amini.type_checker import check_source

LOOPS = """set total to 0
for each n in [1, 2, 3]
    for each m in [10, 20]
        set total to total + n * m
    end
end
say total
for each c in "ab"
    say c
end
for each n in []
    say n
end
"""


@pytest.mark.parametrize("mode", ["tree", "bytecode", "async"])
def test_for_each_execution(mode):
    output = []
    if mode == "tree":
        run(LOOPS, output=output.append)
    elif mode == "bytecode":
        execute_bytecode(compile_source(LOOPS), output=output.append)
    else:
        asyncio.run(run_async(LOOPS, output=output.append))
    assert output == [180, "a", "b"]


def test_for_each_evaluates_collection_once():
    output = []
    run(
        """function items()
    say "called"
    return [1, 2]
end
for each value in items()
    say value
end
""",
        output=output.append,
    )
    assert output == ["called", 1, 2]


def test_self_hosted_compiler_handles_for_each(monkeypatch, capsys):
    compiler = Path(__file__).resolve().parents[1] / "selfhost" / "compiler.mini"
    monkeypatch.setenv("AMINI_SOURCE", LOOPS)
    assert main([str(compiler), "--allow-env", "AMINI_SOURCE"]) == 0
    bytecode = json.loads(capsys.readouterr().out)
    output = []
    execute_bytecode(bytecode, output=output.append)
    assert output == [180, "a", "b"]


def test_package_imports_and_type_inference(tmp_path):
    vendor = tmp_path / "vendor"
    (vendor / "math").mkdir(parents=True)
    (vendor / "base").mkdir()
    (vendor / "base" / "main.mini").write_text(
        "function twice(n: Integer) -> Integer\n    return n * 2\nend\n"
    )
    (vendor / "math" / "main.mini").write_text(
        'import "pkg:base" as base\n'
        "function double(n: Integer) -> Integer\n    return base.twice(n)\nend\n"
        'function greeting()\n    return "hello"\nend\n'
    )
    source = 'import "pkg:math" as math\nsay math.double(21)\nsay math.greeting()\n'
    app = tmp_path / "main.mini"
    app.write_text(source)
    output = []
    run_file(app, output=output.append)
    assert output == [42, "hello"]
    output.clear()
    from amini.capabilities import Capabilities
    from amini.runtime import Runtime

    runtime = Runtime(
        output=output.append,
        base_path=tmp_path,
        capabilities=Capabilities(read_roots=(tmp_path,)),
    )
    execute_bytecode(compile_source(source), runtime=runtime)
    assert output == [42, "hello"]
    assert not check_source(source, base_path=tmp_path)
    errors = check_source(
        source + 'say math.double("wrong")\nsay math.greeting() - 1\n',
        base_path=tmp_path,
    )
    assert any("Expected Integer" in str(e) for e in errors)
    assert any("Expected Number" in str(e) for e in errors)


def test_diagnostics_include_imported_source_and_call_stack(tmp_path, capsys):
    (tmp_path / "broken.mini").write_text('function fail()\n    throw "oops"\nend\n')
    app = tmp_path / "main.mini"
    app.write_text(
        'import "broken.mini" as broken\n'
        "function outer()\n    broken.fail()\nend\nouter()\n"
    )
    assert main([str(app)]) == 1
    error = capsys.readouterr().err
    assert f"{tmp_path / 'broken.mini'}:2:" in error
    assert 'throw "oops"' in error
    assert "^" in error
    assert "in fail" in error and "in outer" in error


def test_parser_diagnostics_include_source(tmp_path, capsys):
    app = tmp_path / "bad.mini"
    app.write_text("if true\nsay 1\n")
    assert main([str(app)]) == 1
    error = capsys.readouterr().err
    assert str(app) in error and "Expected 'end'" in error


def test_formatter_preserves_comments_and_is_idempotent(tmp_path, capsys):
    source = (
        'alias choose to if\nchoose true\n# note\nsay "end" # inline\n'
        "otherwise\nfor each x in [1]\nsay x\nfinish\nend\n"
    )
    formatted = format_source(source)
    assert '    # note\n    say "end" # inline' in formatted
    assert "        say x\n    finish\nend\n" in formatted
    assert format_source(formatted) == formatted
    app = tmp_path / "app.mini"
    app.write_text(source)
    assert main(["--format", str(app)]) == 0
    assert capsys.readouterr().out == formatted
    assert app.read_text() == source
    assert main(["--format", "--write", str(app)]) == 0
    assert app.read_text() == formatted


def test_unannotated_return_and_collection_types():
    errors = check_source("""function identity(x)
    return x
end
set data to {"count": 3}
say identity("hello") - 1
say get(data, "count") + 1
say values(data)[0] + "wrong"
""")
    assert len(errors) == 2


@pytest.mark.parametrize("mode", ["tree", "async", "bytecode"])
def test_imported_parse_error_keeps_its_filename(tmp_path, capsys, mode):
    broken = tmp_path / "broken.mini"
    broken.write_text("if true\nsay 1\n")
    app = tmp_path / "main.mini"
    app.write_text('import "broken.mini" as broken\n')
    if mode == "bytecode":
        compiled = tmp_path / "main.amb"
        assert main(["--compile", str(compiled), str(app)]) == 0
        args = ["--run-bytecode", str(compiled)]
    else:
        args = (["--async"] if mode == "async" else []) + [str(app)]
    assert main(args) == 1
    assert str(broken) in capsys.readouterr().err


@pytest.mark.parametrize("mode", ["tree", "async"])
def test_function_stack_includes_source_locations(tmp_path, capsys, mode):
    app = tmp_path / "main.mini"
    app.write_text(
        'function inner()\n    throw "problem"\nend\n'
        "function outer()\n    inner()\nend\nouter()\n"
    )
    assert main((["--async"] if mode == "async" else []) + [str(app)]) == 1
    error = capsys.readouterr().err
    assert f"{app}:2:" in error
    assert f"inner ({app}:5:" in error
    assert f"outer ({app}:7:" in error


def test_bytecode_trace_and_imported_call_diagnostics(tmp_path, capsys):
    module = tmp_path / "broken.mini"
    module.write_text('function fail()\n    throw "oops"\nend\n')
    app = tmp_path / "main.mini"
    app.write_text('import "broken.mini" as broken\nbroken.fail()\n')
    assert main(["--trace", str(app)]) == 1
    error = capsys.readouterr().err
    assert f"{module}:2:" in error
    assert f"in fail ({app}:2:" in error
    compiled = tmp_path / "main.amb"
    assert main(["--compile", str(compiled), str(app)]) == 0
    assert main(["--run-bytecode", "--trace", str(compiled)]) == 1
    assert "oops" in capsys.readouterr().err

import pytest

from amini import run, run_file
from amini.ast_nodes import FunctionDefinitionStatement, TryStatement
from amini.errors import MiniRuntimeError
from amini.parser import ParserError, parse_program


def test_parse_generic_typed_function():
    program = parse_program(
        """
        function identity<T>(value: T) -> T
            return value
        end
        """
    )
    function = program.statements[0]
    assert isinstance(function, FunctionDefinitionStatement)
    assert function.type_parameters == ("T",)
    assert function.parameters[0].type_annotation.name == "T"
    assert function.return_type.name == "T"


def test_parse_try_catch():
    program = parse_program(
        """
        try
            throw "bad"
        catch problem
            say problem
        end
        """
    )
    statement = program.statements[0]
    assert isinstance(statement, TryStatement)
    assert statement.error_name == "problem"


def test_function_return_and_generic_type_inference():
    output = []
    run(
        """
        function identity<T>(value: T) -> T
            return value
        end
        say identity(42)
        say identity("mini")
        """,
        output=output.append,
    )
    assert output == [42, "mini"]


def test_generic_type_parameter_requires_consistent_types():
    with pytest.raises(MiniRuntimeError, match="must have type T"):
        run(
            """
            function same<T>(left: T, right: T) -> T
                return left
            end
            say same(1, "one")
            """,
            output=lambda _: None,
        )


def test_function_return_type_is_checked():
    with pytest.raises(MiniRuntimeError, match="must return String"):
        run(
            """
            function wrong() -> String
                return 10
            end
            say wrong()
            """,
            output=lambda _: None,
        )


def test_lists_maps_and_indexed_assignment():
    output = []
    run(
        """
        set values to [1, 2]
        set values[1] to 7
        set profile to {"name": "A Mini"}
        set profile["name"] to "Mini"
        say values[1]
        say profile["name"]
        """,
        output=output.append,
    )
    assert output == [7, "Mini"]


def test_try_catches_thrown_and_runtime_errors():
    output = []
    run(
        """
        try
            throw "custom failure"
        catch problem
            say problem
        end
        try
            say missing
        catch problem
            say problem
        end
        """,
        output=output.append,
    )
    assert "custom failure" in output[0]
    assert "Undefined variable 'missing'" in output[1]


def test_return_outside_function_is_a_runtime_error():
    with pytest.raises(MiniRuntimeError, match="only be used inside a function"):
        run("return 1")


def test_relative_module_import_and_qualified_call(tmp_path):
    (tmp_path / "math.mini").write_text(
        "function twice(value: Number) -> Number\n    return value * 2\nend\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.mini"
    main.write_text('import "math.mini" as math\nsay math.twice(6)\n', encoding="utf-8")
    output = []
    run_file(main, output=output.append)
    assert output == [12]


def test_import_requires_file_context():
    with pytest.raises(MiniRuntimeError, match="require running from a file"):
        run('import "math.mini" as math')


def test_nested_module_steps_share_execution_budget(tmp_path):
    (tmp_path / "module.mini").write_text("say 1\n", encoding="utf-8")
    main = tmp_path / "main.mini"
    main.write_text('import "module.mini" as module\n', encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="Execution step limit"):
        run_file(main, output=lambda _: None, max_steps=1)


def test_circular_module_import_is_reported(tmp_path):
    (tmp_path / "a.mini").write_text('import "b.mini" as b\n', encoding="utf-8")
    (tmp_path / "b.mini").write_text('import "a.mini" as a\n', encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="Circular import"):
        run_file(tmp_path / "a.mini", output=lambda _: None)


def test_missing_catch_handler_is_syntax_error():
    with pytest.raises(ParserError):
        parse_program("try\n    throw 1\nend\n")


def test_unknown_function_type_is_rejected():
    with pytest.raises(MiniRuntimeError, match="Invalid type annotation 'Nubmer'"):
        run(
            "function broken(value: Nubmer)\n    return value\nend\n",
            output=lambda _: None,
        )


def test_recursive_function_calls_share_runtime_and_step_limit():
    output = []
    run(
        """
        function factorial(value: Integer) -> Integer
            if value is less than or equal to 1
                return 1
            else
                return value * factorial(value - 1)
            end
        end
        say factorial(5)
        """,
        output=output.append,
    )
    assert output == [120]

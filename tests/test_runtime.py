import pytest

from amini.ast_nodes import (
    AssignmentStatement,
    BinaryExpression,
    BinaryOperator,
    BooleanLiteral,
    NameExpression,
    NumberLiteral,
    Program,
    SayStatement,
    SourceLocation,
    StringLiteral,
    UnaryExpression,
    UnaryOperator,
)
from amini.errors import MiniRuntimeError
from amini.runtime import Runtime

LOCATION = SourceLocation(1, 1)


def make_program(*statements):
    return Program(LOCATION, tuple(statements))


def test_say_number():
    output = []
    runtime = Runtime(output.append)
    runtime.execute(make_program(SayStatement(LOCATION, NumberLiteral(LOCATION, 42))))
    assert output == [42]


def test_say_string():
    output = []
    runtime = Runtime(output.append)
    runtime.execute(
        make_program(SayStatement(LOCATION, StringLiteral(LOCATION, "Hello")))
    )
    assert output == ["Hello"]


def test_assignment_and_variable_lookup():
    output = []
    runtime = Runtime(output.append)
    runtime.execute(
        make_program(
            AssignmentStatement(LOCATION, "score", NumberLiteral(LOCATION, 10)),
            SayStatement(LOCATION, NameExpression(LOCATION, "score")),
        )
    )
    assert output == [10]


def test_arithmetic_expression():
    output = []
    runtime = Runtime(output.append)
    expression = BinaryExpression(
        LOCATION,
        NumberLiteral(LOCATION, 5),
        BinaryOperator.ADD,
        NumberLiteral(LOCATION, 3),
    )
    runtime.execute(make_program(SayStatement(LOCATION, expression)))
    assert output == [8]


def test_operator_precedence_is_handled_by_ast():
    output = []
    runtime = Runtime(output.append)
    expression = BinaryExpression(
        LOCATION,
        NumberLiteral(LOCATION, 2),
        BinaryOperator.ADD,
        BinaryExpression(
            LOCATION,
            NumberLiteral(LOCATION, 3),
            BinaryOperator.MULTIPLY,
            NumberLiteral(LOCATION, 4),
        ),
    )
    runtime.execute(make_program(SayStatement(LOCATION, expression)))
    assert output == [14]


def test_boolean_expression():
    output = []
    runtime = Runtime(output.append)
    runtime.execute(
        make_program(SayStatement(LOCATION, BooleanLiteral(LOCATION, True)))
    )
    assert output == [True]


def test_unary_negation():
    output = []
    runtime = Runtime(output.append)
    expression = UnaryExpression(
        LOCATION,
        UnaryOperator.NEGATE,
        NumberLiteral(LOCATION, 5),
    )
    runtime.execute(make_program(SayStatement(LOCATION, expression)))
    assert output == [-5]


def test_logical_not():
    output = []
    runtime = Runtime(output.append)
    expression = UnaryExpression(
        LOCATION,
        UnaryOperator.NOT,
        BooleanLiteral(LOCATION, True),
    )
    runtime.execute(make_program(SayStatement(LOCATION, expression)))
    assert output == [False]


def test_logical_and():
    output = []
    runtime = Runtime(output.append)
    expression = BinaryExpression(
        LOCATION,
        BooleanLiteral(LOCATION, True),
        BinaryOperator.AND,
        BooleanLiteral(LOCATION, False),
    )
    runtime.execute(make_program(SayStatement(LOCATION, expression)))
    assert output == [False]


def test_logical_or():
    output = []
    runtime = Runtime(output.append)
    expression = BinaryExpression(
        LOCATION,
        BooleanLiteral(LOCATION, False),
        BinaryOperator.OR,
        BooleanLiteral(LOCATION, True),
    )
    runtime.execute(make_program(SayStatement(LOCATION, expression)))
    assert output == [True]


def test_undefined_variable_raises_error():
    runtime = Runtime()
    expression = NameExpression(LOCATION, "missing")
    with pytest.raises(MiniRuntimeError, match="Undefined variable"):
        runtime.evaluate(expression)


def test_division_by_zero_raises_error():
    runtime = Runtime()
    expression = BinaryExpression(
        LOCATION,
        NumberLiteral(LOCATION, 10),
        BinaryOperator.DIVIDE,
        NumberLiteral(LOCATION, 0),
    )
    with pytest.raises(MiniRuntimeError, match="Division by zero"):
        runtime.evaluate(expression)


def test_addition_rejects_mixed_types():
    runtime = Runtime()
    expression = BinaryExpression(
        LOCATION,
        NumberLiteral(LOCATION, 10),
        BinaryOperator.ADD,
        StringLiteral(LOCATION, "hello"),
    )
    with pytest.raises(MiniRuntimeError, match="two numbers or two strings"):
        runtime.evaluate(expression)


def test_while_loop_executes_until_condition_is_false():
    from amini import run

    output = []
    run(
        """
        set count to 1
        while count is less than or equal to 5
            say count
            set count to count + 1
        end
        """,
        output=output.append,
    )

    assert output == [1, 2, 3, 4, 5]


def test_nested_while_and_if_execute():
    from amini import run

    output = []
    run(
        """
        set outer to 0
        while outer is less than 2
            set inner to 0
            while inner is less than 2
                if inner is equal to 1
                    say outer
                end
                set inner to inner + 1
            end
            set outer to outer + 1
        end
        """,
        output=output.append,
    )

    assert output == [0, 1]


def test_while_condition_must_be_boolean():
    from amini import run

    with pytest.raises(MiniRuntimeError, match="While condition must be a boolean"):
        run("while 1\n    say 1\nend\n")


def test_execution_step_limit_reports_location_that_exceeds_budget():
    from amini import run

    with pytest.raises(
        MiniRuntimeError, match="Execution step limit of 10 exceeded"
    ) as exc:
        run("while true\n    say 1\nend\n", max_steps=10)

    assert exc.value.location.line == 2


def test_nested_loops_share_one_execution_step_budget():
    from amini import run

    with pytest.raises(MiniRuntimeError, match="Execution step limit"):
        run(
            """
            set outer to 0
            while outer is less than 3
                set inner to 0
                while inner is less than 3
                    set inner to inner + 1
                end
                set outer to outer + 1
            end
            """,
            max_steps=10,
        )


def test_runtime_rejects_invalid_step_limits():
    with pytest.raises(ValueError, match="at least 1"):
        Runtime(max_steps=0)

    with pytest.raises(TypeError, match="integer"):
        Runtime(max_steps=True)


def test_execution_step_limit_stops_empty_infinite_loop():
    from amini import run

    with pytest.raises(MiniRuntimeError, match="Execution step limit"):
        run("while true\nend\n", max_steps=5)

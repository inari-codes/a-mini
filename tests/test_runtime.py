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

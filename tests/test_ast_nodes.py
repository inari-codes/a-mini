from dataclasses import FrozenInstanceError

import pytest

from amini.ast_nodes import (
    AssignmentStatement,
    BinaryExpression,
    BinaryOperator,
    NumberLiteral,
    Program,
    SayStatement,
    SourceLocation,
    StringLiteral,
)


def test_number_literal():
    expression = NumberLiteral(
        location=SourceLocation(1, 1),
        value=42,
    )

    assert expression.value == 42
    assert expression.location == SourceLocation(1, 1)


def test_string_literal():
    expression = StringLiteral(
        location=SourceLocation(1, 5),
        value="Hello",
    )

    assert expression.value == "Hello"


def test_binary_expression():
    expression = BinaryExpression(
        location=SourceLocation(1, 1),
        left=NumberLiteral(
            location=SourceLocation(1, 1),
            value=10,
        ),
        operator=BinaryOperator.ADD,
        right=NumberLiteral(
            location=SourceLocation(1, 6),
            value=5,
        ),
    )

    assert expression.operator == BinaryOperator.ADD
    assert expression.left.value == 10
    assert expression.right.value == 5


def test_nested_expression():
    multiplication = BinaryExpression(
        location=SourceLocation(1, 6),
        left=NumberLiteral(
            location=SourceLocation(1, 6),
            value=5,
        ),
        operator=BinaryOperator.MULTIPLY,
        right=NumberLiteral(
            location=SourceLocation(1, 10),
            value=2,
        ),
    )

    expression = BinaryExpression(
        location=SourceLocation(1, 1),
        left=NumberLiteral(
            location=SourceLocation(1, 1),
            value=10,
        ),
        operator=BinaryOperator.ADD,
        right=multiplication,
    )

    assert expression.operator == BinaryOperator.ADD
    assert expression.right.operator == BinaryOperator.MULTIPLY


def test_assignment_statement():
    statement = AssignmentStatement(
        location=SourceLocation(1, 1),
        name="score",
        value=NumberLiteral(
            location=SourceLocation(1, 16),
            value=100,
        ),
    )

    assert statement.name == "score"
    assert statement.value.value == 100


def test_say_statement():
    statement = SayStatement(
        location=SourceLocation(1, 1),
        value=StringLiteral(
            location=SourceLocation(1, 5),
            value="Hello",
        ),
    )

    assert statement.value.value == "Hello"


def test_program():
    statement = SayStatement(
        location=SourceLocation(1, 1),
        value=StringLiteral(
            location=SourceLocation(1, 5),
            value="Hello",
        ),
    )

    program = Program(
        location=SourceLocation(1, 1),
        statements=(statement,),
    )

    assert len(program.statements) == 1
    assert program.statements[0] == statement


def test_ast_nodes_are_immutable():
    expression = NumberLiteral(
        location=SourceLocation(1, 1),
        value=42,
    )

    with pytest.raises(FrozenInstanceError):
        expression.value = 100

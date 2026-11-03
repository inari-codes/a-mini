import pytest

from amini.ast_nodes import (
    BinaryExpression,
    BinaryOperator,
    NameExpression,
    NumberLiteral,
    StringLiteral,
    UnaryExpression,
    UnaryOperator,
)
from amini.parser import ParserError, parse_expression


def test_parse_number():
    expression = parse_expression("42")

    assert isinstance(expression, NumberLiteral)
    assert expression.value == 42


def test_parse_float():
    expression = parse_expression("3.14")

    assert isinstance(expression, NumberLiteral)
    assert expression.value == 3.14


def test_parse_string():
    expression = parse_expression('"Hello"')

    assert isinstance(expression, StringLiteral)
    assert expression.value == "Hello"


def test_parse_variable():
    expression = parse_expression("score")

    assert isinstance(expression, NameExpression)
    assert expression.name == "score"


def test_parse_addition():
    expression = parse_expression("10 + 5")

    assert isinstance(expression, BinaryExpression)
    assert expression.operator == BinaryOperator.ADD


def test_operator_precedence():
    expression = parse_expression("10 + 5 * 2")

    assert expression.operator == BinaryOperator.ADD
    assert expression.right.operator == BinaryOperator.MULTIPLY


def test_parentheses_override_precedence():
    expression = parse_expression("(10 + 5) * 2")

    assert expression.operator == BinaryOperator.MULTIPLY
    assert expression.left.operator == BinaryOperator.ADD


def test_parse_unary_minus():
    expression = parse_expression("-10")

    assert isinstance(expression, UnaryExpression)
    assert expression.operator == UnaryOperator.NEGATE


def test_operators_are_left_associative():
    expression = parse_expression("10 - 5 - 2")

    assert expression.operator == BinaryOperator.SUBTRACT
    assert expression.left.operator == BinaryOperator.SUBTRACT


def test_unexpected_token():
    with pytest.raises(ParserError):
        parse_expression("10 20")


def test_missing_closing_parenthesis():
    with pytest.raises(ParserError):
        parse_expression("(10 + 5")

def test_empty_expression():
    with pytest.raises(ParserError):
        parse_expression("")


def test_missing_right_operand():
    with pytest.raises(ParserError):
        parse_expression("10 +")


def test_division_and_multiplication_are_left_associative():
    expression = parse_expression("10 / 2 * 3")

    assert expression.operator == BinaryOperator.MULTIPLY
    assert expression.left.operator == BinaryOperator.DIVIDE


def test_unary_minus_precedence():
    expression = parse_expression("-2 * 3")

    assert expression.operator == BinaryOperator.MULTIPLY
    assert isinstance(expression.left, UnaryExpression)


def test_nested_unary_minus():
    expression = parse_expression("--2")

    assert isinstance(expression, UnaryExpression)
    assert isinstance(expression.operand, UnaryExpression)

def test_parse_greater_than():
    expression = parse_expression("score is greater than 10")

    assert isinstance(expression, BinaryExpression)
    assert expression.operator == BinaryOperator.GREATER


def test_parse_more_than():
    expression = parse_expression("score is more than 10")

    assert isinstance(expression, BinaryExpression)
    assert expression.operator == BinaryOperator.GREATER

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
    StringLiteral,
    UnaryExpression,
    UnaryOperator,
)
from amini.parser import ParserError, parse_expression, parse_program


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


def test_parse_true():
    expression = parse_expression("true")

    assert isinstance(expression, BooleanLiteral)
    assert expression.value is True


def test_parse_false():
    expression = parse_expression("false")

    assert isinstance(expression, BooleanLiteral)
    assert expression.value is False


def test_parse_and():
    expression = parse_expression("true and false")

    assert isinstance(expression, BinaryExpression)
    assert expression.operator == BinaryOperator.AND


def test_parse_or():
    expression = parse_expression("true or false")

    assert isinstance(expression, BinaryExpression)
    assert expression.operator == BinaryOperator.OR


def test_and_has_higher_precedence_than_or():
    expression = parse_expression("true or false and true")

    assert expression.operator == BinaryOperator.OR
    assert expression.right.operator == BinaryOperator.AND


def test_parse_not():
    expression = parse_expression("not true")

    assert isinstance(expression, UnaryExpression)
    assert expression.operator == UnaryOperator.NOT


def test_not_has_higher_precedence_than_and():
    expression = parse_expression("not true and false")

    assert expression.operator == BinaryOperator.AND
    assert isinstance(expression.left, UnaryExpression)
    assert expression.left.operator == UnaryOperator.NOT


def test_keywords_are_case_insensitive():
    expression = parse_expression("TRUE AND FALSE")

    assert expression.operator == BinaryOperator.AND
    assert expression.left.value is True
    assert expression.right.value is False


def test_comparison_keywords_are_case_insensitive():
    expression = parse_expression("score IS GREATER THAN 10")

    assert expression.operator == BinaryOperator.GREATER


def test_variable_names_preserve_case():
    expression = parse_expression("Score")

    assert isinstance(expression, NameExpression)
    assert expression.name == "Score"


def test_parse_say_statement():
    program = parse_program('say "Hello"')

    assert len(program.statements) == 1
    assert isinstance(program.statements[0], SayStatement)
    assert program.statements[0].value.value == "Hello"


def test_parse_assignment_statement():
    program = parse_program("set score to 100")

    statement = program.statements[0]

    assert isinstance(statement, AssignmentStatement)
    assert statement.name == "score"
    assert statement.value.value == 100


def test_parse_multiple_statements():
    program = parse_program('say "Hello"\nset score to 100\nsay score')

    assert len(program.statements) == 3
    assert isinstance(program.statements[0], SayStatement)
    assert isinstance(program.statements[1], AssignmentStatement)
    assert isinstance(program.statements[2], SayStatement)


def test_parse_assignment_with_expression():
    program = parse_program("set total to 10 + 5 * 2")

    statement = program.statements[0]

    assert isinstance(statement, AssignmentStatement)
    assert statement.value.operator == BinaryOperator.ADD
    assert statement.value.right.operator == BinaryOperator.MULTIPLY


def test_parse_empty_program():
    program = parse_program("")

    assert isinstance(program, Program)
    assert program.statements == ()


def test_parse_program_with_blank_lines():
    program = parse_program('\nsay "First"\n\nsay "Second"\n')

    assert len(program.statements) == 2


def test_unknown_statement():
    with pytest.raises(ParserError):
        parse_program("dance")


def test_parse_if_statement():
    from amini.ast_nodes import IfStatement

    program = parse_program(
        """
        if true
            say "Passed!"
        end
        """
    )

    statement = program.statements[0]

    assert isinstance(statement, IfStatement)
    assert len(statement.then_branch) == 1
    assert statement.else_branch is None


def test_parse_if_else_statement():
    from amini.ast_nodes import IfStatement

    program = parse_program(
        """
        if false
            say "Passed!"
        else
            say "Failed!"
        end
        """
    )

    statement = program.statements[0]

    assert isinstance(statement, IfStatement)
    assert len(statement.then_branch) == 1
    assert len(statement.else_branch) == 1


def test_parse_nested_if_statement():
    from amini.ast_nodes import IfStatement

    program = parse_program(
        """
        if true
            if false
                say "A"
            end
        end
        """
    )

    outer = program.statements[0]
    inner = outer.then_branch[0]

    assert isinstance(outer, IfStatement)
    assert isinstance(inner, IfStatement)


def test_parse_if_without_end_raises_error():
    import pytest

    from amini.parser import ParserError

    with pytest.raises(ParserError):
        parse_program(
            """
            if true
                say "Hello"
            """
        )


def test_parse_while_statement():
    from amini.ast_nodes import WhileStatement

    program = parse_program(
        """
        while count is less than 3
            say count
        end
        """
    )

    statement = program.statements[0]
    assert isinstance(statement, WhileStatement)
    assert len(statement.body) == 1


def test_parse_nested_while_and_if_statements():
    from amini.ast_nodes import IfStatement, WhileStatement

    program = parse_program(
        """
        while true
            if false
                say "A"
            end
        end
        """
    )

    outer = program.statements[0]
    assert isinstance(outer, WhileStatement)
    assert isinstance(outer.body[0], IfStatement)


def test_parse_while_without_end_raises_error():
    with pytest.raises(ParserError):
        parse_program("while true\n    say 1\n")

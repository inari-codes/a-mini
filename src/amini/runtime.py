from .ast_nodes import (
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
from .errors import MiniRuntimeError


class Runtime:
    def __init__(self, output=print):
        self.variables = {}
        self.output = output

    def execute(self, program: Program) -> None:
        for statement in program.statements:
            if isinstance(statement, SayStatement):
                self.output(self.evaluate(statement.value))
            elif isinstance(statement, AssignmentStatement):
                self.variables[statement.name] = self.evaluate(statement.value)
            else:
                raise MiniRuntimeError(
                    f"Unsupported statement: {type(statement).__name__}",
                    statement.location,
                )

    def evaluate(self, expression):
        if isinstance(expression, NumberLiteral):
            return expression.value

        if isinstance(expression, StringLiteral):
            return expression.value

        if isinstance(expression, BooleanLiteral):
            return expression.value

        if isinstance(expression, NameExpression):
            if expression.name not in self.variables:
                raise MiniRuntimeError(
                    f"Undefined variable '{expression.name}'",
                    expression.location,
                )
            return self.variables[expression.name]

        if isinstance(expression, UnaryExpression):
            value = self.evaluate(expression.operand)

            if expression.operator == UnaryOperator.NEGATE:
                if not self.is_number(value):
                    raise MiniRuntimeError(
                        "Unary minus requires a number",
                        expression.location,
                    )
                return -value

            if expression.operator == UnaryOperator.NOT:
                if not isinstance(value, bool):
                    raise MiniRuntimeError(
                        "'not' requires a boolean",
                        expression.location,
                    )
                return not value

        if isinstance(expression, BinaryExpression):
            return self.evaluate_binary(expression)

        raise MiniRuntimeError(
            f"Unsupported expression: {type(expression).__name__}",
            expression.location,
        )

    def evaluate_binary(self, expression: BinaryExpression):
        operator = expression.operator
        left = self.evaluate(expression.left)

        if operator == BinaryOperator.AND:
            if not isinstance(left, bool):
                raise MiniRuntimeError(
                    "'and' requires booleans",
                    expression.location,
                )
            if not left:
                return False

            right = self.evaluate(expression.right)
            if not isinstance(right, bool):
                raise MiniRuntimeError(
                    "'and' requires booleans",
                    expression.location,
                )
            return right

        if operator == BinaryOperator.OR:
            if not isinstance(left, bool):
                raise MiniRuntimeError(
                    "'or' requires booleans",
                    expression.location,
                )
            if left:
                return True

            right = self.evaluate(expression.right)
            if not isinstance(right, bool):
                raise MiniRuntimeError(
                    "'or' requires booleans",
                    expression.location,
                )
            return right

        right = self.evaluate(expression.right)

        if operator == BinaryOperator.ADD:
            if self.is_number(left) and self.is_number(right):
                return left + right
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            raise MiniRuntimeError(
                "'+' requires two numbers or two strings",
                expression.location,
            )

        if operator in (
            BinaryOperator.SUBTRACT,
            BinaryOperator.MULTIPLY,
            BinaryOperator.DIVIDE,
        ):
            if not self.is_number(left) or not self.is_number(right):
                raise MiniRuntimeError(
                    "Arithmetic operators require numbers",
                    expression.location,
                )

            if operator == BinaryOperator.SUBTRACT:
                return left - right
            if operator == BinaryOperator.MULTIPLY:
                return left * right
            if right == 0:
                raise MiniRuntimeError("Division by zero", expression.location)
            return left / right

        if operator in (
            BinaryOperator.EQUAL,
            BinaryOperator.NOT_EQUAL,
        ):
            if operator == BinaryOperator.EQUAL:
                return left == right
            return left != right

        if operator in (
            BinaryOperator.LESS,
            BinaryOperator.LESS_EQUAL,
            BinaryOperator.GREATER,
            BinaryOperator.GREATER_EQUAL,
        ):
            if type(left) is not type(right) or not (
                self.is_number(left) or isinstance(left, str)
            ):
                raise MiniRuntimeError(
                    "Comparison requires two numbers or two strings of the same type",
                    expression.location,
                )

            if operator == BinaryOperator.LESS:
                return left < right
            if operator == BinaryOperator.LESS_EQUAL:
                return left <= right
            if operator == BinaryOperator.GREATER:
                return left > right
            return left >= right

        raise MiniRuntimeError(
            f"Unsupported operator: {operator}",
            expression.location,
        )

    @staticmethod
    def is_number(value) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

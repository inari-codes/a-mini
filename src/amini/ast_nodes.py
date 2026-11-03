from dataclasses import dataclass
from enum import Enum, auto

# Source information


@dataclass(frozen=True, slots=True)
class SourceLocation:
    line: int
    column: int


# AST base classes


@dataclass(frozen=True, slots=True)
class Node:
    location: SourceLocation


@dataclass(frozen=True, slots=True)
class Statement(Node):
    pass


@dataclass(frozen=True, slots=True)
class Expression(Node):
    pass


# Operators


class UnaryOperator(Enum):
    NEGATE = auto()
    NOT = auto()


class BinaryOperator(Enum):
    ADD = auto()
    SUBTRACT = auto()
    MULTIPLY = auto()
    DIVIDE = auto()

    EQUAL = auto()
    NOT_EQUAL = auto()
    LESS = auto()
    LESS_EQUAL = auto()
    GREATER = auto()
    GREATER_EQUAL = auto()

    AND = auto()
    OR = auto()


# Expressions


@dataclass(frozen=True, slots=True)
class NumberLiteral(Expression):
    value: int | float


@dataclass(frozen=True, slots=True)
class StringLiteral(Expression):
    value: str


@dataclass(frozen=True, slots=True)
class BooleanLiteral(Expression):
    value: bool


@dataclass(frozen=True, slots=True)
class NameExpression(Expression):
    name: str


@dataclass(frozen=True, slots=True)
class UnaryExpression(Expression):
    operator: UnaryOperator
    operand: Expression


@dataclass(frozen=True, slots=True)
class BinaryExpression(Expression):
    left: Expression
    operator: BinaryOperator
    right: Expression


# Statements


@dataclass(frozen=True, slots=True)
class SayStatement(Statement):
    value: Expression


@dataclass(frozen=True, slots=True)
class AssignmentStatement(Statement):
    name: str
    value: Expression


@dataclass(frozen=True, slots=True)
class Program(Node):
    statements: tuple[Statement, ...]

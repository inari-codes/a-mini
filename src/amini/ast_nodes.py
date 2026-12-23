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
class NullLiteral(Expression):
    pass


@dataclass(frozen=True, slots=True)
class AwaitExpression(Expression):
    value: Expression


@dataclass(frozen=True, slots=True)
class SpawnExpression(Expression):
    call: Expression


@dataclass(frozen=True, slots=True)
class NameExpression(Expression):
    name: str


@dataclass(frozen=True, slots=True)
class CallExpression(Expression):
    name: str
    arguments: tuple[Expression, ...]
    module_name: str | None = None


@dataclass(frozen=True, slots=True)
class ListExpression(Expression):
    elements: tuple[Expression, ...]


@dataclass(frozen=True, slots=True)
class MapExpression(Expression):
    entries: tuple[tuple[Expression, Expression], ...]


@dataclass(frozen=True, slots=True)
class IndexExpression(Expression):
    collection: Expression
    index: Expression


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
class ExpressionStatement(Statement):
    value: Expression


@dataclass(frozen=True, slots=True)
class AssignmentStatement(Statement):
    name: str
    value: Expression
    index: Expression | None = None


@dataclass(frozen=True, slots=True)
class IfStatement(Statement):
    condition: Expression
    then_branch: tuple[Statement, ...]
    else_branch: tuple[Statement, ...] | None


@dataclass(frozen=True, slots=True)
class WhileStatement(Statement):
    condition: Expression
    body: tuple[Statement, ...]


@dataclass(frozen=True, slots=True)
class TypeReference:
    name: str
    arguments: tuple[TypeReference, ...] = ()


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str
    type_annotation: TypeReference | None = None


@dataclass(frozen=True, slots=True)
class FunctionDefinitionStatement(Statement):
    name: str
    type_parameters: tuple[str, ...]
    parameters: tuple[Parameter, ...]
    return_type: TypeReference | None
    body: tuple[Statement, ...]
    is_async: bool = False


@dataclass(frozen=True, slots=True)
class ReturnStatement(Statement):
    value: Expression | None


@dataclass(frozen=True, slots=True)
class ImportStatement(Statement):
    path: str
    alias: str


@dataclass(frozen=True, slots=True)
class TryStatement(Statement):
    body: tuple[Statement, ...]
    error_name: str
    handler: tuple[Statement, ...]


@dataclass(frozen=True, slots=True)
class WithStatement(Statement):
    resource: Expression
    name: str
    body: tuple[Statement, ...]


@dataclass(frozen=True, slots=True)
class ThrowStatement(Statement):
    value: Expression


@dataclass(frozen=True, slots=True)
class Program(Node):
    statements: tuple[Statement, ...]

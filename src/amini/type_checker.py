"""Optional static analysis for A Mini source programs.

Unknown values remain Any. Runtime checks still apply.
"""

from dataclasses import dataclass
from pathlib import Path

from . import ast_nodes as ast
from .lexer import LexerError
from .module_paths import package_path
from .parser import ParserError, parse_program
from .runtime import STANDARD_LIBRARY_BUILTINS


def typ(name, *args):
    return ast.TypeReference(name, tuple(args))


ANY = typ("Any")
INT = typ("Integer")
FLOAT = typ("Float")
NUMBER = typ("Number")
STRING = typ("String")
BOOL = typ("Boolean")
VOID = typ("Void")
LIST = typ("List", ANY)
MAP = typ("Map", ANY, ANY)
NUMERIC = {"Integer", "Float", "Number"}
ALIASES = {
    "any": "Any",
    "object": "Any",
    "number": "Number",
    "int": "Integer",
    "integer": "Integer",
    "float": "Float",
    "string": "String",
    "text": "String",
    "boolean": "Boolean",
    "bool": "Boolean",
    "void": "Void",
    "list": "List",
    "array": "List",
    "map": "Map",
    "dictionary": "Map",
}


def canonical(t):
    return typ(
        ALIASES.get(t.name.lower(), t.name), *(canonical(a) for a in t.arguments)
    )


def describe(t):
    return t.name + (
        "<" + ", ".join(map(describe, t.arguments)) + ">" if t.arguments else ""
    )


def compatible(expected, actual):
    if "Any" in (expected.name, actual.name):
        return True
    if expected.name == "Number" and actual.name in NUMERIC:
        return True
    return (
        expected.name == actual.name
        and len(expected.arguments) == len(actual.arguments)
        and all(compatible(a, b) for a, b in zip(expected.arguments, actual.arguments))
    )


def join(a, b):
    if a == b:
        return a
    if a.name in NUMERIC and b.name in NUMERIC:
        return NUMBER
    if a.name == b.name and len(a.arguments) == len(b.arguments):
        return typ(a.name, *(join(x, y) for x, y in zip(a.arguments, b.arguments)))
    return ANY


@dataclass(frozen=True)
class TypeDiagnostic:
    message: str
    location: ast.SourceLocation

    def __str__(self):
        return f"{self.message} at line {self.location.line}, column {self.location.column}"


# Builtins with fixed signatures. Collection helpers are inferred separately.
SIGNATURES = {
    "lower": ((STRING,), STRING),
    "upper": ((STRING,), STRING),
    "trim": ((STRING,), STRING),
    "split": ((STRING, STRING), typ("List", STRING)),
    "join": ((typ("List", STRING), STRING), STRING),
    "replace": ((STRING, STRING, STRING), STRING),
    "starts_with": ((STRING, STRING), BOOL),
    "ends_with": ((STRING, STRING), BOOL),
    "contains": ((ANY, ANY), BOOL),
    "length": ((ANY,), INT),
    "parse_int": ((STRING,), INT),
    "parse_float": ((STRING,), FLOAT),
    "to_string": ((ANY,), STRING),
    "json_encode": ((ANY,), STRING),
    "json_decode": ((STRING,), ANY),
    "utc_now": ((), STRING),
    "http_get": ((STRING,), STRING),
    "http_post": ((STRING, STRING), STRING),
    "env": ((STRING, STRING), STRING),
    "range": ((INT,), typ("List", INT)),
    "slice": ((ANY, INT, INT), ANY),
    "has_key": ((MAP, ANY), BOOL),
    "keys": ((MAP,), LIST),
    "values": ((MAP,), LIST),
    "merge": ((MAP, MAP), MAP),
    "get": ((MAP, ANY, ANY), ANY),
    "append": ((LIST, ANY), LIST),
    "extend": ((LIST, LIST), LIST),
    "remove": ((ANY, ANY), ANY),
    "sort": ((LIST,), LIST),
    "reverse": ((LIST,), LIST),
    "unique": ((LIST,), LIST),
}


class TypeChecker:
    def __init__(self, base_path=None):
        self.diagnostics = []
        self.functions = {}
        self.parameters = set()
        self.return_type = None
        self.in_function = False
        self.base_path = Path(base_path) if base_path is not None else None
        self.modules = {}
        self.module_checkers = {}
        self.inferring = set()

    def error(self, node, message):
        self.diagnostics.append(TypeDiagnostic(message, node.location))

    def require(self, node, expected, actual):
        if not compatible(expected, actual):
            self.error(node, f"Expected {describe(expected)}, got {describe(actual)}")

    def annotation(self, node, t, params):
        if t is None:
            return ANY
        t = canonical(t)
        arity = {
            "Any": 0,
            "Number": 0,
            "Integer": 0,
            "Float": 0,
            "String": 0,
            "Boolean": 0,
            "Void": 0,
            "List": 1,
            "Map": 2,
        }
        if t.name in params:
            expected = 0
        elif t.name in arity:
            expected = arity[t.name]
        else:
            self.error(node, f"Unknown type '{t.name}'")
            return ANY
        if t.name in ("List", "Map") and not t.arguments:
            return LIST if t.name == "List" else MAP
        if len(t.arguments) != expected:
            self.error(node, f"{t.name} expects {expected} type argument(s)")
            return ANY
        return typ(t.name, *(self.annotation(node, a, params) for a in t.arguments))

    def check(self, program):
        for stmt in program.statements:
            if isinstance(stmt, ast.FunctionDefinitionStatement):
                self.functions[stmt.name] = stmt
        self.block(program.statements, {})
        return self.diagnostics

    def block(self, statements, scope):
        returns = False
        for s in statements:
            if isinstance(s, ast.AssignmentStatement):
                value = self.expression(s.value, scope)
                if s.index is not None:
                    collection = self.name(s, s.name, scope)
                    index = self.expression(s.index, scope)
                    if collection.name == "List":
                        self.require(s, INT, index)
                        self.require(s, collection.arguments[0], value)
                    elif collection.name == "Map":
                        self.require(s, collection.arguments[0], index)
                        self.require(s, collection.arguments[1], value)
                    elif collection != ANY:
                        self.error(s, "Indexed assignment requires a list or map")
                else:
                    if s.name in scope:
                        self.require(s, scope[s.name], value)
                    else:
                        scope[s.name] = value
            elif isinstance(
                s, (ast.SayStatement, ast.ExpressionStatement, ast.ThrowStatement)
            ):
                self.expression(s.value, scope)
            elif isinstance(s, ast.ReturnStatement):
                value = VOID if s.value is None else self.expression(s.value, scope)
                if not self.in_function:
                    self.error(s, "Return outside a function")
                elif self.return_type is not None:
                    self.require(s, self.return_type, value)
                returns = True
            elif isinstance(s, ast.FunctionDefinitionStatement):
                old = self.in_function, self.return_type, self.parameters
                self.in_function = True
                self.parameters = set(s.type_parameters)
                self.return_type = (
                    self.annotation(s, s.return_type, self.parameters)
                    if s.return_type
                    else None
                )
                local = dict(scope)
                for p in s.parameters:
                    local[p.name] = self.annotation(
                        s, p.type_annotation, self.parameters
                    )
                complete = self.block(s.body, local)
                if self.return_type not in (None, ANY, VOID) and not complete:
                    self.error(s, "Function may finish without returning a value")
                self.in_function, self.return_type, self.parameters = old
            elif isinstance(s, ast.IfStatement):
                self.require(s, BOOL, self.expression(s.condition, scope))
                left, right = dict(scope), dict(scope)
                a = self.block(s.then_branch, left)
                b = self.block(s.else_branch or (), right)
                for key in left.keys() & right.keys():
                    if key not in scope:
                        scope[key] = join(left[key], right[key])
                returns = returns or (a and b)
            elif isinstance(s, ast.WhileStatement):
                self.require(s, BOOL, self.expression(s.condition, scope))
                self.block(s.body, dict(scope))
            elif isinstance(s, ast.TryStatement):
                a = self.block(s.body, dict(scope))
                b = self.block(s.handler, {**scope, s.error_name: STRING})
                returns = returns or (a and b)
            elif isinstance(s, ast.WithStatement):
                self.expression(s.resource, scope)
                self.block(s.body, {**scope, s.name: ANY})
            elif isinstance(s, ast.ImportStatement) and self.base_path is not None:
                try:
                    path = self.base_path / package_path(s.path, self.base_path)
                    program = parse_program(path.read_text(encoding="utf-8"))
                    self.modules[s.alias] = {
                        f.name: f
                        for f in program.statements
                        if isinstance(f, ast.FunctionDefinitionStatement)
                    }
                    checker = TypeChecker(path.parent)
                    checker.functions = self.modules[s.alias]
                    self.module_checkers[s.alias] = checker
                except (OSError, ValueError, LexerError, ParserError) as error:
                    self.error(s, f"Cannot inspect import '{s.path}': {error}")
        return returns

    def name(self, node, name, scope):
        if name not in scope:
            self.error(node, f"Unknown variable '{name}'")
        return scope.get(name, ANY)

    def expression(self, e, scope):
        if isinstance(e, ast.NumberLiteral):
            return INT if type(e.value) is int else FLOAT
        if isinstance(e, ast.StringLiteral):
            return STRING
        if isinstance(e, ast.BooleanLiteral):
            return BOOL
        if isinstance(e, ast.NullLiteral):
            return VOID
        if isinstance(e, ast.NameExpression):
            return self.name(e, e.name, scope)
        if isinstance(e, ast.ListExpression):
            items = [self.expression(x, scope) for x in e.elements]
            return typ("List", self.combine(items))
        if isinstance(e, ast.MapExpression):
            keys, values = [], []
            for k, v in e.entries:
                keys.append(self.expression(k, scope))
                values.append(self.expression(v, scope))
            return typ("Map", self.combine(keys), self.combine(values))
        if isinstance(e, ast.IndexExpression):
            collection = self.expression(e.collection, scope)
            index = self.expression(e.index, scope)
            if collection.name == "List":
                self.require(e, INT, index)
                return collection.arguments[0]
            if collection.name == "Map":
                self.require(e, collection.arguments[0], index)
                return collection.arguments[1]
            if collection == STRING:
                self.require(e, INT, index)
                return STRING
            if collection != ANY:
                self.error(e, "Value is not indexable")
            return ANY
        if isinstance(e, ast.UnaryExpression):
            value = self.expression(e.operand, scope)
            if e.operator == ast.UnaryOperator.NOT:
                self.require(e, BOOL, value)
                return BOOL
            self.require(e, NUMBER, value)
            return value
        if isinstance(e, ast.BinaryExpression):
            a, b = self.expression(e.left, scope), self.expression(e.right, scope)
            op = e.operator
            if op in (ast.BinaryOperator.AND, ast.BinaryOperator.OR):
                self.require(e, BOOL, a)
                self.require(e, BOOL, b)
                return BOOL
            if op in (ast.BinaryOperator.EQUAL, ast.BinaryOperator.NOT_EQUAL):
                return BOOL
            if op in (
                ast.BinaryOperator.LESS,
                ast.BinaryOperator.LESS_EQUAL,
                ast.BinaryOperator.GREATER,
                ast.BinaryOperator.GREATER_EQUAL,
            ):
                if a != STRING or b != STRING:
                    self.require(e, NUMBER, a)
                    self.require(e, NUMBER, b)
                return BOOL
            if (
                op == ast.BinaryOperator.ADD
                and a in (STRING, ANY)
                and b in (STRING, ANY)
            ):
                return STRING if a == b == STRING else ANY
            self.require(e, NUMBER, a)
            self.require(e, NUMBER, b)
            return FLOAT if op == ast.BinaryOperator.DIVIDE else join(a, b)
        if isinstance(e, (ast.AwaitExpression, ast.SpawnExpression)):
            self.expression(
                e.value if isinstance(e, ast.AwaitExpression) else e.call, scope
            )
            return ANY
        if isinstance(e, ast.CallExpression):
            args = [self.expression(a, scope) for a in e.arguments]
            functions = (
                self.modules.get(e.module_name, {}) if e.module_name else self.functions
            )
            if e.name in functions:
                fn = functions[e.name]
                if len(args) != len(fn.parameters):
                    self.error(e, f"{e.name} expects {len(fn.parameters)} argument(s)")
                bindings = {}

                def match(expected, actual):
                    expected = canonical(expected)
                    if expected.name in fn.type_parameters:
                        previous = bindings.setdefault(expected.name, actual)
                        self.require(e, previous, actual)
                    elif (
                        expected.name == actual.name
                        and expected.arguments
                        and actual.arguments
                    ):
                        for x, y in zip(expected.arguments, actual.arguments):
                            match(x, y)
                    else:
                        self.require(e, expected, actual)

                for p, actual in zip(fn.parameters, args):
                    expected = p.type_annotation
                    if expected:
                        match(expected, actual)

                def substitute(t):
                    t = canonical(t)
                    return bindings.get(
                        t.name, typ(t.name, *(substitute(a) for a in t.arguments))
                    )

                if fn.return_type:
                    return substitute(fn.return_type)
                checker = self.module_checkers[e.module_name] if e.module_name else self
                return checker.infer_return(fn, args, {} if e.module_name else scope)
            if e.module_name:
                if e.module_name in self.modules:
                    self.error(e, f"Unknown function '{e.module_name}.{e.name}'")
                return ANY
            if e.name not in STANDARD_LIBRARY_BUILTINS:
                self.error(e, f"Unknown function '{e.name}'")
                return ANY
            if e.name in SIGNATURES:
                expected, result = SIGNATURES[e.name]
                # Some builtins accept optional arguments.
                minimum = {"split": 1, "env": 1, "get": 2, "range": 1}.get(
                    e.name, len(expected)
                )
                if e.name == "range":
                    expected = (INT, INT, INT)
                if not minimum <= len(args) <= len(expected):
                    self.error(e, f"Wrong number of arguments for {e.name}")
                for want, actual in zip(expected, args):
                    self.require(e, want, actual)
                if e.name in ("keys", "values") and args and args[0].name == "Map":
                    return typ("List", args[0].arguments[0 if e.name == "keys" else 1])
                if e.name == "get" and len(args) >= 2 and args[0].name == "Map":
                    key, value = args[0].arguments
                    self.require(e, key, args[1])
                    return join(value, args[2]) if len(args) > 2 else value
                if e.name == "remove" and len(args) >= 2:
                    if args[0].name == "List":
                        self.require(e, INT, args[1])
                    elif args[0].name == "Map":
                        self.require(e, args[0].arguments[0], args[1])
                    elif args[0] != ANY:
                        self.error(e, "remove expects a list or map")
                    return args[0]
                if e.name == "append" and len(args) >= 2 and args[0].name == "List":
                    return typ("List", join(args[0].arguments[0], args[1]))
                if (
                    e.name == "extend"
                    and len(args) >= 2
                    and all(a.name == "List" for a in args[:2])
                ):
                    return typ("List", join(args[0].arguments[0], args[1].arguments[0]))
                if (
                    e.name
                    in ("append", "extend", "remove", "sort", "reverse", "unique")
                    and args
                ):
                    return args[0] if args[0].name == "List" else LIST
                if e.name == "slice" and args:
                    return args[0] if args[0].name in ("String", "List") else ANY
                return result
            return ANY
        return ANY

    @staticmethod
    def combine(items):
        if not items:
            return ANY
        result = items[0]
        for item in items[1:]:
            result = join(result, item)
        return result

    def infer_return(self, fn, args, scope):
        if fn.name in self.inferring:
            return ANY
        self.inferring.add(fn.name)
        diagnostic_count = len(self.diagnostics)
        local = dict(scope)
        for parameter, actual in zip(fn.parameters, args):
            local[parameter.name] = actual

        def returns(statements):
            result = []
            for statement in statements:
                if isinstance(statement, ast.ReturnStatement):
                    result.append(
                        VOID
                        if statement.value is None
                        else self.expression(statement.value, local)
                    )
                elif (
                    isinstance(statement, ast.AssignmentStatement)
                    and statement.index is None
                ):
                    local[statement.name] = self.expression(statement.value, local)
                elif isinstance(statement, ast.IfStatement):
                    result.extend(returns(statement.then_branch))
                    result.extend(returns(statement.else_branch or ()))
            return result

        try:
            values = returns(fn.body)
            return self.combine(values) if values else VOID
        finally:
            del self.diagnostics[diagnostic_count:]
            self.inferring.remove(fn.name)


def check_source(source, *, base_path=None):
    """Return source-located diagnostics without executing the program."""
    return TypeChecker(base_path).check(parse_program(source))

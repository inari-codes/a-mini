from .ast_nodes import (
    AssignmentStatement,
    AwaitExpression,
    BinaryExpression,
    BinaryOperator,
    BooleanLiteral,
    CallExpression,
    Expression,
    ExpressionStatement,
    FunctionDefinitionStatement,
    IfStatement,
    ImportStatement,
    IndexExpression,
    ListExpression,
    MapExpression,
    NameExpression,
    NullLiteral,
    NumberLiteral,
    Parameter,
    Program,
    ReturnStatement,
    SayStatement,
    SourceLocation,
    SpawnExpression,
    StringLiteral,
    ThrowStatement,
    TryStatement,
    TypeReference,
    UnaryExpression,
    UnaryOperator,
    WhileStatement,
    WithStatement,
)
from .lexer import tokenize
from .tokens import Token, TokenKind


class ParserError(Exception):
    def __init__(self, message: str, token: Token) -> None:
        self.line = token.line
        self.column = token.column
        super().__init__(f"{message} at line {self.line}, column {self.column}")


class Parser:
    MAX_PARSE_DEPTH = 64
    MAX_NUMERIC_LITERAL_DIGITS = 1024

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0
        self.expression_depth = 0
        self.statement_depth = 0
        self.keyword_aliases = {
            "print": "say", "show": "say", "let": "set", "define": "function",
            "otherwise": "else", "finish": "end",
        }
        self.aliases = {}

    def resolve_word(self, word):
        resolved = self.resolve_call(word)
        return self.keyword_aliases.get(resolved.lower(), resolved)

    def resolve_call(self, word):
        while word in self.aliases:
            word = self.aliases[word]
        return word

    def current(self) -> Token:
        return self.tokens[self.position]

    def advance(self) -> Token:
        token = self.current()

        if token.kind != TokenKind.EOF:
            self.position += 1

        return token

    def match(self, *kinds: TokenKind) -> bool:
        if self.current().kind in kinds:
            self.advance()
            return True

        return False

    def expect(self, kind: TokenKind, message: str) -> Token:
        if self.current().kind != kind:
            raise ParserError(message, self.current())

        return self.advance()

    def expect_word(self, word: str) -> Token:
        token = self.current()

        if token.kind != TokenKind.IDENTIFIER or self.resolve_word(token.value).lower() != word.lower():
            raise ParserError(f"Expected '{word}'", token)

        return self.advance()

    # Programs and statements

    def parse_program(self) -> Program:
        statements = []
        first_token = self.current()

        while self.match(TokenKind.NEWLINE):
            pass

        while self.current().kind != TokenKind.EOF:
            statement = self.parse_statement()
            if statement is not None:
                statements.append(statement)

            if self.current().kind not in (
                TokenKind.NEWLINE,
                TokenKind.EOF,
            ):
                raise ParserError(
                    "Expected a new line after statement",
                    self.current(),
                )

            while self.match(TokenKind.NEWLINE):
                pass

        return Program(
            location=SourceLocation(
                first_token.line,
                first_token.column,
            ),
            statements=tuple(statements),
        )

    def parse_statement(self):
        self.statement_depth += 1
        if self.statement_depth > self.MAX_PARSE_DEPTH:
            self.statement_depth -= 1
            raise ParserError(
                f"Block nesting limit of {self.MAX_PARSE_DEPTH} exceeded",
                self.current(),
            )
        try:
            return self._parse_statement()
        finally:
            self.statement_depth -= 1

    def _parse_statement(self):
        token = self.current()

        if token.kind != TokenKind.IDENTIFIER:
            raise ParserError("Expected a statement", token)

        word = self.resolve_word(token.value).lower()

        if word == "alias":
            self.advance()
            alias = self.expect(TokenKind.IDENTIFIER, "Expected an alias name")
            self.expect_word("to")
            target = self.expect(TokenKind.IDENTIFIER, "Expected a word after 'to'")
            name = alias.value
            reserved = {"alias", "say", "set", "if", "else", "end", "while", "for", "each", "in", "function",
                        "async", "return", "import", "try", "catch", "throw", "with",
                        "await", "spawn", "true", "false", "null"}
            if (name.lower() in reserved or name in self.aliases
                or name.lower() in self.keyword_aliases):
                raise ParserError("Alias name is already a language word", alias)
            resolved = self.resolve_word(target.value)
            if resolved == name:
                raise ParserError("Alias would refer to itself", alias)
            self.aliases[name] = resolved
            return None

        if word == "say":
            self.advance()
            return SayStatement(
                location=SourceLocation(token.line, token.column),
                value=self.parse_expression(),
            )

        if word == "set":
            self.advance()

            name_token = self.expect(
                TokenKind.IDENTIFIER,
                "Expected a variable name after 'set'",
            )

            index = None
            if self.match(TokenKind.LEFT_BRACKET):
                index = self.parse_expression()
                self.expect(
                    TokenKind.RIGHT_BRACKET, "Expected ']' after assignment index"
                )

            if self.current().kind == TokenKind.IDENTIFIER and self.current().value.lower() == "be":
                self.advance()
            else:
                self.expect_word("to")

            return AssignmentStatement(
                location=SourceLocation(token.line, token.column),
                name=name_token.value,
                value=self.parse_expression(),
                index=index,
            )

        if word == "if":
            return self.parse_if_statement()

        if word == "while":
            return self.parse_while_statement()

        if word == "for":
            return self.parse_for_each_statement()

        if word == "function":
            return self.parse_function_definition()

        if word == "async":
            self.advance()
            return self.parse_function_definition(is_async=True)

        if word == "return":
            return self.parse_return_statement()

        if word == "import":
            return self.parse_import_statement()

        if word == "try":
            return self.parse_try_statement()

        if word == "with":
            return self.parse_with_statement()

        if word == "throw":
            self.advance()
            return ThrowStatement(
                SourceLocation(token.line, token.column), self.parse_expression()
            )

        if (
            word in ("await", "spawn")
            or self.position + 1 < len(self.tokens)
            and self.tokens[self.position + 1].kind
            in (TokenKind.LEFT_PAREN, TokenKind.DOT)
        ):
            expression = self.parse_expression()
            if isinstance(
                expression, (CallExpression, AwaitExpression, SpawnExpression)
            ):
                return ExpressionStatement(expression.location, expression)

        raise ParserError("Unknown statement", token)

    def parse_if_statement(self) -> IfStatement:
        token = self.expect_word("if")
        condition = self.parse_expression()

        self.expect(
            TokenKind.NEWLINE,
            "Expected a new line after if condition",
        )

        then_branch = self.parse_block(("else", "end"))
        else_branch = None

        if (
            self.current().kind == TokenKind.IDENTIFIER
            and self.resolve_word(self.current().value).lower() == "else"
        ):
            self.advance()

            self.expect(
                TokenKind.NEWLINE,
                "Expected a new line after 'else'",
            )

            else_branch = self.parse_block(("end",))

        self.expect_word("end")

        return IfStatement(
            location=SourceLocation(token.line, token.column),
            condition=condition,
            then_branch=tuple(then_branch),
            else_branch=(tuple(else_branch) if else_branch is not None else None),
        )

    def parse_while_statement(self) -> WhileStatement:
        token = self.expect_word("while")
        condition = self.parse_expression()

        self.expect(
            TokenKind.NEWLINE,
            "Expected a new line after while condition",
        )

        body = self.parse_block(("end",))
        self.expect_word("end")

        return WhileStatement(
            location=SourceLocation(token.line, token.column),
            condition=condition,
            body=tuple(body),
        )

    def parse_for_each_statement(self):
        token = self.expect_word("for")
        self.expect_word("each")
        name = self.expect(TokenKind.IDENTIFIER, "Expected a loop variable").value
        self.expect_word("in")
        collection = self.parse_expression()
        self.expect(TokenKind.NEWLINE, "Expected a new line after for each collection")
        body = self.parse_block(("end",))
        self.expect_word("end")
        loc = SourceLocation(token.line, token.column)
        # These names cannot be written in source. Evaluate the collection once.
        items = f"\x00items{self.position}"
        index = f"\x00index{self.position}"
        items_ref = NameExpression(loc, items)
        index_ref = NameExpression(loc, index)
        condition = BinaryExpression(
            loc,
            index_ref,
            BinaryOperator.LESS,
            CallExpression(loc, "length", (items_ref,)),
        )
        loop_body = (
            AssignmentStatement(loc, name, IndexExpression(loc, items_ref, index_ref)),
            *body,
            AssignmentStatement(
                loc,
                index,
                BinaryExpression(
                    loc, index_ref, BinaryOperator.ADD, NumberLiteral(loc, 1)
                ),
            ),
        )
        return IfStatement(
            loc,
            BooleanLiteral(loc, True),
            (
                AssignmentStatement(loc, items, collection),
                AssignmentStatement(loc, index, NumberLiteral(loc, 0)),
                WhileStatement(loc, condition, loop_body),
            ),
            None,
        )

    def parse_function_definition(
        self, *, is_async: bool = False
    ) -> FunctionDefinitionStatement:
        token = self.expect_word("function")
        name = self.expect(TokenKind.IDENTIFIER, "Expected a function name").value
        type_parameters = []

        if self.match(TokenKind.LESS):
            type_parameters.append(
                self.expect(TokenKind.IDENTIFIER, "Expected a type parameter").value
            )
            while self.match(TokenKind.COMMA):
                type_parameters.append(
                    self.expect(TokenKind.IDENTIFIER, "Expected a type parameter").value
                )
            self.expect(TokenKind.GREATER, "Expected '>' after type parameters")

        self.expect(TokenKind.LEFT_PAREN, "Expected '(' after function name")
        parameters = []
        if self.current().kind != TokenKind.RIGHT_PAREN:
            while True:
                parameter_name = self.expect(
                    TokenKind.IDENTIFIER, "Expected a parameter name"
                ).value
                type_annotation = None
                if self.match(TokenKind.COLON):
                    type_annotation = self.parse_type_reference()
                parameters.append(Parameter(parameter_name, type_annotation))
                if not self.match(TokenKind.COMMA):
                    break
        self.expect(TokenKind.RIGHT_PAREN, "Expected ')' after parameters")

        return_type = None
        if self.match(TokenKind.ARROW):
            return_type = self.parse_type_reference()

        self.expect(TokenKind.NEWLINE, "Expected a new line after function signature")
        body = self.parse_block(("end",))
        self.expect_word("end")
        return FunctionDefinitionStatement(
            location=SourceLocation(token.line, token.column),
            name=name,
            type_parameters=tuple(type_parameters),
            parameters=tuple(parameters),
            return_type=return_type,
            body=tuple(body),
            is_async=is_async,
        )

    def parse_type_reference(self, depth: int = 1) -> TypeReference:
        if depth > self.MAX_PARSE_DEPTH:
            raise ParserError(
                f"Type nesting limit of {self.MAX_PARSE_DEPTH} exceeded",
                self.current(),
            )
        name = self.expect(TokenKind.IDENTIFIER, "Expected a type name").value
        arguments = []
        if self.match(TokenKind.LESS):
            arguments.append(self.parse_type_reference(depth + 1))
            while self.match(TokenKind.COMMA):
                arguments.append(self.parse_type_reference(depth + 1))
            self.expect(TokenKind.GREATER, "Expected '>' after type arguments")
        return TypeReference(name, tuple(arguments))

    def parse_return_statement(self) -> ReturnStatement:
        token = self.expect_word("return")
        value = None
        if self.current().kind not in (TokenKind.NEWLINE, TokenKind.EOF):
            value = self.parse_expression()
        return ReturnStatement(SourceLocation(token.line, token.column), value)

    def parse_import_statement(self) -> ImportStatement:
        token = self.expect_word("import")
        path_token = self.expect(TokenKind.STRING, "Expected a quoted module path")
        self.expect_word("as")
        alias = self.expect(TokenKind.IDENTIFIER, "Expected a module alias").value
        return ImportStatement(
            SourceLocation(token.line, token.column), path_token.value, alias
        )

    def parse_with_statement(self) -> WithStatement:
        token = self.expect_word("with")
        resource = self.parse_expression()
        self.expect_word("as")
        name = self.expect(TokenKind.IDENTIFIER, "Expected a resource name").value
        self.expect(TokenKind.NEWLINE, "Expected a new line after resource declaration")
        body = self.parse_block(("end",))
        self.expect_word("end")
        return WithStatement(
            SourceLocation(token.line, token.column), resource, name, tuple(body)
        )

    def parse_try_statement(self) -> TryStatement:
        token = self.expect_word("try")
        self.expect(TokenKind.NEWLINE, "Expected a new line after 'try'")
        body = self.parse_block(("catch", "end"))
        self.expect_word("catch")
        error_name = self.expect(
            TokenKind.IDENTIFIER, "Expected an error variable after 'catch'"
        ).value
        self.expect(TokenKind.NEWLINE, "Expected a new line after catch variable")
        handler = self.parse_block(("end",))
        self.expect_word("end")
        return TryStatement(
            SourceLocation(token.line, token.column),
            tuple(body),
            error_name,
            tuple(handler),
        )

    def parse_block(self, stop_words: tuple[str, ...]) -> list:
        statements = []

        while self.match(TokenKind.NEWLINE):
            pass

        while True:
            token = self.current()

            if token.kind == TokenKind.IDENTIFIER and self.resolve_word(token.value).lower() in stop_words:
                return statements

            if token.kind == TokenKind.EOF:
                raise ParserError(
                    f"Expected '{stop_words[-1]}' before end of file",
                    token,
                )

            statement = self.parse_statement()
            if statement is not None:
                statements.append(statement)

            if self.current().kind not in (
                TokenKind.NEWLINE,
                TokenKind.EOF,
            ):
                raise ParserError(
                    "Expected a new line after statement",
                    self.current(),
                )

            while self.match(TokenKind.NEWLINE):
                pass

    # Expressions

    def parse_postfix(self, expression: Expression) -> Expression:
        while self.match(TokenKind.LEFT_BRACKET):
            index = self.parse_expression()
            self.expect(TokenKind.RIGHT_BRACKET, "Expected ']' after index")
            expression = IndexExpression(expression.location, expression, index)
        return expression

    def parse_expression(self) -> Expression:
        self.expression_depth += 1
        if self.expression_depth > self.MAX_PARSE_DEPTH:
            self.expression_depth -= 1
            raise ParserError(
                f"Expression nesting limit of {self.MAX_PARSE_DEPTH} exceeded",
                self.current(),
            )
        try:
            return self.parse_or()
        finally:
            self.expression_depth -= 1

    def parse_or(self) -> Expression:
        expression = self.parse_and()

        while self.matches_words(("or",)):
            operator_token = self.advance()
            right = self.parse_and()

            expression = BinaryExpression(
                location=SourceLocation(
                    operator_token.line,
                    operator_token.column,
                ),
                left=expression,
                operator=BinaryOperator.OR,
                right=right,
            )

        return expression

    def parse_and(self) -> Expression:
        expression = self.parse_not()

        while self.matches_words(("and",)):
            operator_token = self.advance()
            right = self.parse_not()

            expression = BinaryExpression(
                location=SourceLocation(
                    operator_token.line,
                    operator_token.column,
                ),
                left=expression,
                operator=BinaryOperator.AND,
                right=right,
            )

        return expression

    def parse_not(self) -> Expression:
        operators = []
        while self.matches_words(("not",)):
            operators.append(self.advance())
        expression = self.parse_comparison()
        for token in reversed(operators):
            expression = UnaryExpression(
                location=SourceLocation(token.line, token.column),
                operator=UnaryOperator.NOT,
                operand=expression,
            )
        return expression

    def parse_comparison(self) -> Expression:
        left = self.parse_addition()

        comparisons = [
            (
                ("is", "greater", "than", "or", "equal", "to"),
                BinaryOperator.GREATER_EQUAL,
            ),
            (
                ("is", "less", "than", "or", "equal", "to"),
                BinaryOperator.LESS_EQUAL,
            ),
            (("is", "not", "equal", "to"), BinaryOperator.NOT_EQUAL),
            (("is", "greater", "than"), BinaryOperator.GREATER),
            (("is", "more", "than"), BinaryOperator.GREATER),
            (("is", "less", "than"), BinaryOperator.LESS),
            (("is", "equal", "to"), BinaryOperator.EQUAL),
        ]

        for words, operator in comparisons:
            if self.matches_words(words):
                operator_token = self.current()

                for _ in words:
                    self.advance()

                right = self.parse_addition()

                return BinaryExpression(
                    location=SourceLocation(
                        operator_token.line,
                        operator_token.column,
                    ),
                    left=left,
                    operator=operator,
                    right=right,
                )

        return left

    def matches_words(self, words: tuple[str, ...]) -> bool:
        for offset, word in enumerate(words):
            index = min(
                self.position + offset,
                len(self.tokens) - 1,
            )
            token = self.tokens[index]

            if (
                token.kind != TokenKind.IDENTIFIER
                or token.value.lower() != word.lower()
            ):
                return False

        return True

    def parse_addition(self) -> Expression:
        expression = self.parse_term()

        while self.current().kind in (
            TokenKind.PLUS,
            TokenKind.MINUS,
        ):
            operator_token = self.advance()
            right = self.parse_term()

            operator = (
                BinaryOperator.ADD
                if operator_token.kind == TokenKind.PLUS
                else BinaryOperator.SUBTRACT
            )

            expression = BinaryExpression(
                location=SourceLocation(
                    operator_token.line,
                    operator_token.column,
                ),
                left=expression,
                operator=operator,
                right=right,
            )

        return expression

    def parse_term(self) -> Expression:
        expression = self.parse_unary()

        while self.current().kind in (
            TokenKind.STAR,
            TokenKind.SLASH,
        ):
            operator_token = self.advance()
            right = self.parse_unary()

            operator = (
                BinaryOperator.MULTIPLY
                if operator_token.kind == TokenKind.STAR
                else BinaryOperator.DIVIDE
            )

            expression = BinaryExpression(
                location=SourceLocation(
                    operator_token.line,
                    operator_token.column,
                ),
                left=expression,
                operator=operator,
                right=right,
            )

        return expression

    def parse_unary(self) -> Expression:
        if (
            self.current().kind == TokenKind.IDENTIFIER
            and self.current().value.lower() == "await"
        ):
            token = self.advance()
            return AwaitExpression(
                SourceLocation(token.line, token.column), self.parse_unary()
            )

        operators = []
        while self.match(TokenKind.MINUS):
            operators.append(self.tokens[self.position - 1])
        expression = self.parse_primary()
        for token in reversed(operators):
            expression = UnaryExpression(
                location=SourceLocation(token.line, token.column),
                operator=UnaryOperator.NEGATE,
                operand=expression,
            )
        return expression

    def parse_primary(self) -> Expression:
        token = self.current()

        if self.match(TokenKind.NUMBER):
            if len(token.value.replace(".", "")) > self.MAX_NUMERIC_LITERAL_DIGITS:
                raise ParserError("Number literal is too large", token)
            try:
                value = float(token.value) if "." in token.value else int(token.value)
            except ValueError as error:
                raise ParserError("Invalid number literal", token) from error

            return NumberLiteral(
                location=SourceLocation(token.line, token.column),
                value=value,
            )

        if self.match(TokenKind.STRING):
            return StringLiteral(
                location=SourceLocation(token.line, token.column),
                value=token.value,
            )

        if token.kind == TokenKind.IDENTIFIER and token.value.lower() == "null":
            self.advance()
            return NullLiteral(SourceLocation(token.line, token.column))

        if token.kind == TokenKind.IDENTIFIER and token.value.lower() in (
            "true",
            "false",
        ):
            self.advance()

            return BooleanLiteral(
                location=SourceLocation(token.line, token.column),
                value=token.value.lower() == "true",
            )

        if self.match(TokenKind.LEFT_PAREN):
            expression = self.parse_expression()
            self.expect(TokenKind.RIGHT_PAREN, "Expected ')' after expression")
            return self.parse_postfix(expression)

        if self.match(TokenKind.LEFT_BRACKET):
            elements = []
            if self.current().kind != TokenKind.RIGHT_BRACKET:
                while True:
                    elements.append(self.parse_expression())
                    if not self.match(TokenKind.COMMA):
                        break
            self.expect(TokenKind.RIGHT_BRACKET, "Expected ']' after list elements")
            return self.parse_postfix(
                ListExpression(
                    SourceLocation(token.line, token.column), tuple(elements)
                )
            )

        if self.match(TokenKind.LEFT_BRACE):
            entries = []
            if self.current().kind != TokenKind.RIGHT_BRACE:
                while True:
                    key = self.parse_expression()
                    self.expect(
                        TokenKind.COLON, "Expected ':' between map key and value"
                    )
                    value = self.parse_expression()
                    entries.append((key, value))
                    if not self.match(TokenKind.COMMA):
                        break
            self.expect(TokenKind.RIGHT_BRACE, "Expected '}' after map entries")
            return self.parse_postfix(
                MapExpression(SourceLocation(token.line, token.column), tuple(entries))
            )

        if token.kind == TokenKind.IDENTIFIER and token.value.lower() == "spawn":
            self.advance()
            call = self.parse_primary()
            if not isinstance(call, CallExpression):
                raise ParserError("spawn requires a function call", token)
            return SpawnExpression(SourceLocation(token.line, token.column), call)

        if token.kind == TokenKind.IDENTIFIER:
            self.advance()
            module_name = None
            name = token.value
            if self.match(TokenKind.DOT):
                module_name = name
                name = self.expect(
                    TokenKind.IDENTIFIER, "Expected a function name after '.'"
                ).value
            if self.match(TokenKind.LEFT_PAREN):
                arguments = []
                if self.current().kind != TokenKind.RIGHT_PAREN:
                    while True:
                        arguments.append(self.parse_expression())
                        if not self.match(TokenKind.COMMA):
                            break
                self.expect(TokenKind.RIGHT_PAREN, "Expected ')' after arguments")
                expression = CallExpression(
                    SourceLocation(token.line, token.column),
                    self.resolve_call(name) if module_name is None else name,
                    tuple(arguments),
                    module_name,
                )
            elif module_name is None:
                expression = NameExpression(
                    location=SourceLocation(token.line, token.column),
                    name=name,
                )
            else:
                raise ParserError(
                    "Expected a call after module qualifier", self.current()
                )
            return self.parse_postfix(expression)

        raise ParserError("Expected an expression", token)


def parse_expression(source: str) -> Expression:
    parser = Parser(tokenize(source))
    expression = parser.parse_expression()

    parser.expect(
        TokenKind.EOF,
        "Unexpected token after expression",
    )

    return expression


def parse_program(source: str) -> Program:
    return Parser(tokenize(source)).parse_program()

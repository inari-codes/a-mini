
from .ast_nodes import (
    AssignmentStatement,
    BinaryExpression,
    BinaryOperator,
    BooleanLiteral,
    Expression,
    NameExpression,
    NumberLiteral,
    Program,
    SayStatement,
    SourceLocation,
    StringLiteral,
    UnaryExpression,
    UnaryOperator,
)
from .lexer import tokenize
from .tokens import Token, TokenKind


class ParserError(Exception):
    def __init__(self, message: str, token: Token) -> None:
        self.line = token.line
        self.column = token.column
        super().__init__(
            f"{message} at line {self.line}, column {self.column}"
        )


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0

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

        if (
            token.kind != TokenKind.IDENTIFIER
            or token.value.lower() != word.lower()
        ):
            raise ParserError(f"Expected '{word}'", token)

        return self.advance()

    # Programs and statements

    def parse_program(self) -> Program:
        statements = []
        first_token = self.current()

        while self.match(TokenKind.NEWLINE):
            pass

        while self.current().kind != TokenKind.EOF:
            statements.append(self.parse_statement())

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
        token = self.current()

        if token.kind != TokenKind.IDENTIFIER:
            raise ParserError("Expected a statement", token)

        word = token.value.lower()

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

            self.expect_word("to")

            return AssignmentStatement(
                location=SourceLocation(token.line, token.column),
                name=name_token.value,
                value=self.parse_expression(),
            )

        raise ParserError("Unknown statement", token)

    # Expressions

    def parse_expression(self) -> Expression:
        return self.parse_or()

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
        if self.matches_words(("not",)):
            token = self.advance()

            return UnaryExpression(
                location=SourceLocation(token.line, token.column),
                operator=UnaryOperator.NOT,
                operand=self.parse_not(),
            )

        return self.parse_comparison()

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
        if self.match(TokenKind.MINUS):
            token = self.tokens[self.position - 1]

            return UnaryExpression(
                location=SourceLocation(token.line, token.column),
                operator=UnaryOperator.NEGATE,
                operand=self.parse_unary(),
            )

        return self.parse_primary()

    def parse_primary(self) -> Expression:
        token = self.current()

        if self.match(TokenKind.NUMBER):
            value = (
                float(token.value)
                if "." in token.value
                else int(token.value)
            )

            return NumberLiteral(
                location=SourceLocation(token.line, token.column),
                value=value,
            )

        if self.match(TokenKind.STRING):
            return StringLiteral(
                location=SourceLocation(token.line, token.column),
                value=token.value,
            )

        if (
            token.kind == TokenKind.IDENTIFIER
            and token.value.lower() in ("true", "false")
        ):
            self.advance()

            return BooleanLiteral(
                location=SourceLocation(token.line, token.column),
                value=token.value.lower() == "true",
            )

        if self.match(TokenKind.IDENTIFIER):
            return NameExpression(
                location=SourceLocation(token.line, token.column),
                name=token.value,
            )

        if self.match(TokenKind.LEFT_PAREN):
            expression = self.parse_expression()

            self.expect(
                TokenKind.RIGHT_PAREN,
                "Expected ')' after expression",
            )

            return expression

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


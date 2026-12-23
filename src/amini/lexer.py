from dataclasses import dataclass

from .tokens import Token, TokenKind


class LexerError(Exception):
    def __init__(self, message: str, line: int, column: int) -> None:
        self.line = line
        self.column = column
        super().__init__(f"{message} at line {line}, column {column}")


@dataclass(slots=True)
class Lexer:
    MAX_TOKENS = 200_000

    source: str
    position: int = 0
    line: int = 1
    column: int = 1

    def tokenize(self) -> list[Token]:
        tokens: list[Token] = []

        while not self.is_at_end():
            if len(tokens) >= self.MAX_TOKENS:
                raise self.error(f"Token limit of {self.MAX_TOKENS} exceeded")
            char = self.current()

            if char in " \t\r":
                self.advance()
                continue

            if char == "\n":
                tokens.append(self.make_token(TokenKind.NEWLINE, "\n"))
                self.advance()
                self.line += 1
                self.column = 1
                continue

            if char == "#":
                self.skip_comment()
                continue

            if char.isalpha() or char == "_":
                tokens.append(self.read_identifier())
                continue

            if char.isdigit():
                tokens.append(self.read_number())
                continue

            if char == '"':
                tokens.append(self.read_string())
                continue

            token = self.read_symbol()

            if token is None:
                raise self.error(f"Unexpected character {char!r}")

            tokens.append(token)

        tokens.append(Token(TokenKind.EOF, "", self.line, self.column))
        return tokens

    def current(self) -> str:
        return self.source[self.position]

    def peek(self) -> str:
        next_position = self.position + 1

        if next_position >= len(self.source):
            return ""

        return self.source[next_position]

    def is_at_end(self) -> bool:
        return self.position >= len(self.source)

    def advance(self) -> str:
        char = self.current()
        self.position += 1
        self.column += 1
        return char

    def make_token(self, kind: TokenKind, value: str) -> Token:
        return Token(kind, value, self.line, self.column)

    def error(self, message: str) -> LexerError:
        return LexerError(message, self.line, self.column)

    def skip_comment(self) -> None:
        while not self.is_at_end() and self.current() != "\n":
            self.advance()

    def read_identifier(self) -> Token:
        start = self.position
        line = self.line
        column = self.column

        while not self.is_at_end() and (
            self.current().isalnum() or self.current() == "_"
        ):
            self.advance()

        value = self.source[start : self.position]
        return Token(TokenKind.IDENTIFIER, value, line, column)

    def read_number(self) -> Token:
        start = self.position
        line = self.line
        column = self.column

        while not self.is_at_end() and self.current().isdigit():
            self.advance()

        if not self.is_at_end() and self.current() == "." and self.peek().isdigit():
            self.advance()

            while not self.is_at_end() and self.current().isdigit():
                self.advance()

        value = self.source[start : self.position]
        return Token(TokenKind.NUMBER, value, line, column)

    def read_string(self) -> Token:
        line = self.line
        column = self.column
        self.advance()

        characters: list[str] = []

        escapes = {
            "n": "\n",
            "t": "\t",
            '"': '"',
            "\\": "\\",
        }

        while not self.is_at_end():
            char = self.advance()

            if char == '"':
                return Token(
                    TokenKind.STRING,
                    "".join(characters),
                    line,
                    column,
                )

            if char == "\n":
                raise self.error("Unterminated string")

            if char == "\\":
                if self.is_at_end():
                    raise self.error("Unterminated escape sequence")

                escaped = self.advance()

                if escaped not in escapes:
                    raise self.error(f"Unknown escape sequence \\{escaped}")

                char = escapes[escaped]

            characters.append(char)

        raise LexerError("Unterminated string", line, column)

    def read_symbol(self) -> Token | None:
        line = self.line
        column = self.column
        char = self.advance()

        if char == "-" and self.current_is(">"):
            self.advance()
            return Token(TokenKind.ARROW, "->", line, column)

        single_symbols = {
            "+": TokenKind.PLUS,
            "-": TokenKind.MINUS,
            "*": TokenKind.STAR,
            "/": TokenKind.SLASH,
            "(": TokenKind.LEFT_PAREN,
            ")": TokenKind.RIGHT_PAREN,
            "[": TokenKind.LEFT_BRACKET,
            "]": TokenKind.RIGHT_BRACKET,
            "{": TokenKind.LEFT_BRACE,
            "}": TokenKind.RIGHT_BRACE,
            ",": TokenKind.COMMA,
            ":": TokenKind.COLON,
            ".": TokenKind.DOT,
        }

        if char in single_symbols:
            return Token(single_symbols[char], char, line, column)

        double_symbols = {
            "=": (TokenKind.EQUAL, TokenKind.EQUAL_EQUAL),
            "!": (TokenKind.BANG, TokenKind.BANG_EQUAL),
            "<": (TokenKind.LESS, TokenKind.LESS_EQUAL),
            ">": (TokenKind.GREATER, TokenKind.GREATER_EQUAL),
        }

        if char in double_symbols:
            single, double = double_symbols[char]

            if self.current_is("="):
                self.advance()
                return Token(double, char + "=", line, column)

            return Token(single, char, line, column)

        return None

    def current_is(self, char: str) -> bool:
        return not self.is_at_end() and self.current() == char


def tokenize(source: str) -> list[Token]:
    return Lexer(source).tokenize()

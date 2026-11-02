import pytest

from amini.lexer import LexerError, tokenize
from amini.tokens import TokenKind


def test_identifier_and_number():
    tokens = tokenize("score 42")

    assert tokens[0].kind == TokenKind.IDENTIFIER
    assert tokens[0].value == "score"

    assert tokens[1].kind == TokenKind.NUMBER
    assert tokens[1].value == "42"


def test_string():
    tokens = tokenize('say "Hello, world!"')

    assert tokens[0].value == "say"
    assert tokens[1].kind == TokenKind.STRING
    assert tokens[1].value == "Hello, world!"


def test_arithmetic_symbols():
    tokens = tokenize("10 + 5 * 2")

    kinds = [token.kind for token in tokens]

    assert kinds == [
        TokenKind.NUMBER,
        TokenKind.PLUS,
        TokenKind.NUMBER,
        TokenKind.STAR,
        TokenKind.NUMBER,
        TokenKind.EOF,
    ]


def test_newlines():
    tokens = tokenize("say 1\nsay 2")

    assert sum(token.kind == TokenKind.NEWLINE for token in tokens) == 1


def test_comments():
    tokens = tokenize("say 1 # this is a comment\nsay 2")

    identifiers = [
        token.value for token in tokens if token.kind == TokenKind.IDENTIFIER
    ]

    assert identifiers == ["say", "say"]


def test_unterminated_string():
    with pytest.raises(LexerError):
        tokenize('"Hello')

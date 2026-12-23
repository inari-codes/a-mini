"""Indent A Mini blocks while preserving comments and expression spelling."""

from .lexer import tokenize
from .parser import parse_program
from .tokens import TokenKind


def format_source(source, *, indent=4):
    if indent < 1:
        raise ValueError("indent must be positive")
    parse_program(source)
    lines = source.splitlines()
    tokens_by_line = {}
    for token in tokenize(source):
        if token.kind not in (TokenKind.NEWLINE, TokenKind.EOF):
            tokens_by_line.setdefault(token.line, []).append(token)
    aliases = {
        "print": "say",
        "show": "say",
        "let": "set",
        "define": "function",
        "otherwise": "else",
        "finish": "end",
    }
    depth = 0
    result = []
    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        tokens = tokens_by_line.get(number, [])
        word = (
            tokens[0].value.lower()
            if tokens and tokens[0].kind == TokenKind.IDENTIFIER
            else ""
        )
        word = aliases.get(word, word)
        if word in ("end", "else", "catch"):
            depth = max(0, depth - 1)
        result.append(" " * (depth * indent) + stripped if stripped else "")
        if word == "alias" and len(tokens) >= 4:
            target = tokens[3].value.lower()
            aliases[tokens[1].value.lower()] = aliases.get(target, target)
        if word in (
            "if",
            "while",
            "for",
            "function",
            "async",
            "try",
            "with",
            "else",
            "catch",
        ):
            depth += 1
    return "\n".join(result).rstrip() + ("\n" if result else "")

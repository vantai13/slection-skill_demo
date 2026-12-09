"""Source-position helpers for a heuristic C index."""

from bisect import bisect_right
from dataclasses import dataclass
import re

TOKEN = re.compile(
    r"^[ \t]*\#(?:[^\n\\]|\\[^\n]|\\\n)*|//[^\n]*|/\*.*?\*/"
    r'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
    re.MULTILINE | re.DOTALL,
)
INVOCATION = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
NON_CALLS = {"if", "for", "while", "switch", "sizeof", "return", "_Alignof", "_Generic", "_Static_assert"}
BRACES = re.compile(r"[{}]")
PARENS = re.compile(r"[()]")


def mask_source(text):
    return TOKEN.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), text)


def matching(mask, start, tokens):
    depth = 0
    opener = mask[start]
    for match in tokens.finditer(mask, start):
        depth += 1 if match[0] == opener else -1
        if depth == 0:
            return match.start()
    return None


def invocations(mask, start=0, end=None):
    for match in INVOCATION.finditer(mask, start, len(mask) if end is None else end):
        if match[1] in NON_CALLS:
            continue
        close = matching(mask, match.end() - 1, PARENS)
        if close is not None and (end is None or close < end):
            yield match, close


@dataclass(frozen=True)
class Function:
    name: str
    open_brace: int
    close_brace: int
    internal: bool


class CSource:
    def __init__(self, text):
        self.text = text
        self.mask = mask_source(text)
        self.newlines = [match.start() for match in re.finditer("\n", text)]

    def line(self, offset):
        return bisect_right(self.newlines, offset - 1) + 1

    def functions(self):
        offset = 0
        opening = re.compile(r"\s*\{")
        for match, close in invocations(self.mask):
            if match.start() < offset:
                continue
            brace = opening.match(self.mask, close + 1)
            if not brace:
                continue
            start = brace.end() - 1
            end = matching(self.mask, start, BRACES)
            if end is None:
                continue
            boundary = max(self.mask.rfind(token, offset, match.start()) for token in (";", "}", "{"))
            prefix = self.mask[max(offset, boundary + 1):match.start()]
            if "=" in prefix or re.search(r"\btypedef\b", prefix):
                continue
            yield Function(match[1], start, end, bool(re.search(r"\bstatic\b", prefix)))
            offset = end + 1

    def calls(self, function):
        for match, close in invocations(self.mask, function.open_brace + 1, function.close_brace):
            yield match[1], self.line(match.start()), self.text[match.start():close + 1]

    def declarations(self):
        semicolon = re.compile(r"\s*;")
        for match, close in invocations(self.mask):
            if semicolon.match(self.mask, close + 1):
                boundary = max(self.mask.rfind(token, 0, match.start()) for token in (";", "}", "{"))
                prefix = self.mask[boundary + 1:match.start()]
                if prefix.strip() and not re.search(r"\b(?:typedef|static)\b|[=()]", prefix):
                    yield match[1]

"""Pure utilities for normalizing, escaping, and classifying fund search queries."""

import re
from dataclasses import dataclass

from app.services.fund_classification import normalize_name


@dataclass(frozen=True)
class ParsedSearchQuery:
    """Classified search query representation."""

    raw_query: str
    is_scheme_code: bool
    is_isin: bool
    scheme_code: int | None
    isin: str | None
    tokens: list[str]


_ISIN_RE = re.compile(r"^[A-Za-z]{2}[A-Za-z0-9]{10}$")


def escape_like_wildcards(text: str) -> str:
    """Escape SQL LIKE wildcard characters so user input % and _ are treated literally.

    Backslash is escaped first, followed by % and _.
    """
    escaped = text.replace("\\", "\\\\")
    escaped = escaped.replace("%", "\\%")
    escaped = escaped.replace("_", "\\_")
    return escaped


def is_scheme_code_query(text: str) -> bool:
    """Return True if query consists entirely of digits."""
    cleaned = text.strip()
    return bool(cleaned and cleaned.isdigit())


def is_isin_query(text: str) -> bool:
    """Return True if query matches 12-character alphanumeric ISIN format."""
    cleaned = text.strip()
    return bool(_ISIN_RE.match(cleaned))


def parse_search_query(query: str) -> ParsedSearchQuery:
    """Parse search query into structured tokens and query classification."""
    cleaned = query.strip()
    if not cleaned:
        return ParsedSearchQuery(
            raw_query="",
            is_scheme_code=False,
            is_isin=False,
            scheme_code=None,
            isin=None,
            tokens=[],
        )

    if is_scheme_code_query(cleaned):
        try:
            code = int(cleaned)
            return ParsedSearchQuery(
                raw_query=cleaned,
                is_scheme_code=True,
                is_isin=False,
                scheme_code=code,
                isin=None,
                tokens=[cleaned],
            )
        except ValueError:
            pass

    if is_isin_query(cleaned):
        return ParsedSearchQuery(
            raw_query=cleaned,
            is_scheme_code=False,
            is_isin=True,
            scheme_code=None,
            isin=cleaned.upper(),
            tokens=[cleaned.lower()],
        )

    normalized = normalize_name(cleaned)
    tokens = [t for t in normalized.split() if t]

    return ParsedSearchQuery(
        raw_query=cleaned,
        is_scheme_code=False,
        is_isin=False,
        scheme_code=None,
        isin=None,
        tokens=tokens,
    )


# ----------------------------------------------------------------------
# Document RAG Query Tokenizer & Pure Postgres `simple` TSQuery Builder
# ----------------------------------------------------------------------

DOC_QUERY_MAX_CHARS: int = 300

DOC_STOPWORDS: frozenset[str] = frozenset(
    {
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "where",
        "when",
        "why",
        "how",
        "much",
        "many",
        "does",
        "do",
        "did",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "the",
        "a",
        "an",
        "of",
        "for",
        "in",
        "on",
        "to",
        "my",
        "me",
        "i",
        "tell",
        "about",
        "give",
        "show",
        "please",
        "can",
        "could",
        "would",
        "should",
        "with",
        "from",
        "by",
        "at",
        "as",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "and",
        "or",
        "but",
        "not",
        "no",
        "if",
        "than",
        "then",
        "into",
        "out",
        "up",
        "down",
        "over",
        "under",
        "between",
        "through",
        "have",
        "has",
        "had",
        "will",
        "shall",
        "may",
        "might",
        "you",
        "your",
        "we",
        "our",
        "they",
        "their",
        "them",
    }
)

_DOC_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def tokenize_retrieval_text(text: str, *, max_chars: int | None = None) -> list[str]:
    """Lowercase, extract [a-z0-9]+(\\.[0-9]+)? tokens, and remove stopwords."""
    scoped = text[:max_chars] if max_chars is not None else text
    raw_tokens = _DOC_TOKEN_RE.findall(scoped.lower())
    return [tok for tok in raw_tokens if tok not in DOC_STOPWORDS]


def tokenize_retrieval_query(query: str, *, max_chars: int = DOC_QUERY_MAX_CHARS) -> list[str]:
    """Tokenize retrieval query preserving distinct token order capped at max_chars."""
    tokens = tokenize_retrieval_text(query, max_chars=max_chars)
    seen: set[str] = set()
    unique: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            unique.append(tok)
    return unique


def build_simple_tsquery(query: str, *, max_chars: int = DOC_QUERY_MAX_CHARS) -> str:
    """Build a safe PostgreSQL to_tsquery('simple', ...) expression joined with OR."""
    tokens = tokenize_retrieval_query(query, max_chars=max_chars)
    if not tokens:
        return ""
    quoted_terms = [f"'{tok.replace(chr(39), chr(39) * 2)}'" for tok in tokens]
    return " | ".join(quoted_terms)

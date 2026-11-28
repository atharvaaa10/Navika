"""Unit tests for document FTS query normalization and SQL injection immunity."""

from app.services.search_query import (
    DOC_QUERY_MAX_CHARS,
    build_simple_tsquery,
    tokenize_retrieval_query,
    tokenize_retrieval_text,
)


def test_tokenize_retrieval_query_filters_stopwords_and_keeps_financial_terms() -> None:
    tokens = tokenize_retrieval_query("What is the TER, exit load 1.05% and ELSS lock-in?")
    assert "what" not in tokens
    assert "the" not in tokens
    assert "ter" in tokens
    assert "exit" in tokens
    assert "load" in tokens
    assert "1.05" in tokens
    assert "elss" in tokens
    assert "lock" in tokens


def test_build_simple_tsquery_strips_hostile_operators_and_punctuation() -> None:
    hostile = "exit' OR 1=1; -- (load) & ! :* DROP TABLE documents;"
    tsq = build_simple_tsquery(hostile)
    assert tsq is not None
    # Each term is cleanly quoted for to_tsquery('simple', ...), no raw SQL/operator injection
    for char in (";", "--", "(", ")", "&", "!", ":"):
        assert char not in tsq
    assert "'exit'" in tsq
    assert "'load'" in tsq
    assert " | " in tsq

    # Pure stopwords or punctuation -> empty tsquery string
    assert build_simple_tsquery("what is the and or?!!!") == ""


def test_tokenize_respects_max_chars_and_preserves_text_numbers() -> None:
    long_q = ("expense " * 100)[:500]
    assert len(long_q) > DOC_QUERY_MAX_CHARS
    q_tokens = tokenize_retrieval_query(long_q)
    # Truncates at 300 chars cleanly (producing 'expense' and trailing truncated prefix)
    assert len(q_tokens) <= 2
    assert "expense" in q_tokens

    text_tokens = tokenize_retrieval_text("Exit load is 1.00% if redeemed within 365 days.")
    assert "1.00" in text_tokens
    assert "365" in text_tokens

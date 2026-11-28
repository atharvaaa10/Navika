"""Unit tests for page-aware prose and table chunking plus Hypothesis invariants."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.doc_chunker import ChunkPageInput, chunk_document_pages
from app.services.doc_pdf import DocumentExtractionError


def test_chunk_document_pages_never_mixes_pages_and_tracks_sections() -> None:
    pages = [
        ChunkPageInput(
            page_number=1,
            prose_text="INVESTMENT OBJECTIVE:\nSeek long-term capital growth across large-cap equities.\n\nPORTFOLIO SUMMARY:\nWeighted average PE is 24.5x.",
            tables=[[["Stock", "Weight"], ["HDFC Bank", "9.5%"], ["ICICI Bank", "8.2%"]]],
        ),
        ChunkPageInput(
            page_number=2,
            prose_text="Direct Plan TER is 0.55% per annum. Exit load is 1% within 12 months.",
            tables=[],
        ),
    ]
    chunks = chunk_document_pages(pages)
    assert len(chunks) == 3

    assert chunks[0].page_number == 1
    assert chunks[0].chunk_type == "text"
    assert chunks[0].section == "PORTFOLIO SUMMARY"

    assert chunks[1].page_number == 1
    assert chunks[1].chunk_type == "table"
    assert chunks[1].section == "PORTFOLIO SUMMARY"
    assert "Stock | Weight" in chunks[1].content

    assert chunks[2].page_number == 2
    assert chunks[2].chunk_type == "text"
    assert chunks[2].section == "PORTFOLIO SUMMARY"
    assert [c.chunk_index for c in chunks] == [0, 1, 2]


def test_chunk_prose_word_boundary_splits_and_overlap() -> None:
    sentences = [
        f"Sentence number {i} describes mutual fund returns and risk clearly." for i in range(25)
    ]
    text = " ".join(sentences)
    chunks = chunk_document_pages(
        [ChunkPageInput(page_number=1, prose_text=text, tables=[])],
        target_chars=250,
        max_chars=320,
        overlap_chars=80,
    )
    assert len(chunks) >= 4
    for c in chunks:
        assert len(c.content) <= 320
        assert c.char_count == len(c.content)
        # No partial word truncation at ends
        assert not c.content.endswith("descri")

    # Consecutive chunk carries overlap from preceding tail
    assert chunks[0].content.split()[-1] in chunks[1].content


def test_chunk_table_repeats_header_when_split() -> None:
    rows = [["Security", "Allocation (%)"]] + [
        [f"Issuer Corp {i}", f"{i}.00%"] for i in range(1, 41)
    ]
    chunks = chunk_document_pages(
        [ChunkPageInput(page_number=3, prose_text="", tables=[rows])],
        table_target_chars=350,
    )
    assert len(chunks) >= 3
    for tc in chunks:
        assert tc.chunk_type == "table"
        assert tc.page_number == 3
        assert tc.content.splitlines()[0] == "Security | Allocation (%)"


def test_chunk_document_pages_enforces_max_chunks_limit() -> None:
    text = "\n\n".join([f"Paragraph {i} with distinct content." for i in range(15)])
    with pytest.raises(DocumentExtractionError) as exc_info:
        chunk_document_pages(
            [ChunkPageInput(page_number=1, prose_text=text, tables=[])],
            target_chars=25,
            max_chars=40,
            overlap_chars=0,
            max_chunks=3,
        )
    assert exc_info.value.failure_code == "TOO_MANY_CHUNKS"


@given(
    words=st.lists(
        st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=2, max_size=12),
        min_size=1,
        max_size=120,
    )
)
@settings(max_examples=30, deadline=None)
def test_chunk_property_bounds_and_sequential_indices(words: list[str]) -> None:
    prose = " ".join(words)
    chunks = chunk_document_pages(
        [ChunkPageInput(page_number=1, prose_text=prose, tables=[])],
        target_chars=120,
        max_chars=180,
        overlap_chars=40,
        max_chunks=200,
    )
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    for c in chunks:
        assert 0 < len(c.content) <= 180
        assert c.char_count == len(c.content)

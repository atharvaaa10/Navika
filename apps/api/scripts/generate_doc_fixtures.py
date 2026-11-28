"""Generate committed synthetic PDF factsheet fixtures and expected RAG evaluation questions.

Usage (inside api container or with dev venv):
    python scripts/generate_doc_fixtures.py
"""

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "docs"


def _table_style() -> TableStyle:
    return TableStyle(
        [
            ("GRID", (0, 0), (-1, -1), 0.75, colors.black),
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
    )


def _generate_growth_factsheet(path: Path) -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    story = [
        Paragraph("Synthetic Growth Fund", styles["Title"]),
        Spacer(1, 8),
        Paragraph("FUND OVERVIEW:", styles["Heading2"]),
        Paragraph(
            "Exit load: 1% if redeemed within 365 days of allotment; nil thereafter.",
            styles["Normal"],
        ),
        Paragraph("Category: Equity - Flexi Cap", styles["Normal"]),
        Paragraph("Benchmark: Synthetic Equity TRI", styles["Normal"]),
        Paragraph("Fund manager: A. Example (since January 2020)", styles["Normal"]),
        Paragraph("AUM: Rs 1,234.56 crore as on 30 September 2026", styles["Normal"]),
        Paragraph("Total expense ratio (Direct): 0.95%", styles["Normal"]),
        Paragraph("Minimum SIP: Rs 500", styles["Normal"]),
        Paragraph("Riskometer: Very High", styles["Normal"]),
        PageBreak(),
        Paragraph("Top holdings", styles["Heading2"]),
        Spacer(1, 6),
        Table(
            [
                ["Holding", "Weight (%)"],
                ["Alpha Ltd", "11.20"],
                ["Beta Ltd", "10.80"],
                ["Gamma Ltd", "10.50"],
                ["Delta Ltd", "10.10"],
                ["Epsilon Ltd", "9.80"],
            ],
            colWidths=[220, 120],
            style=_table_style(),
        ),
    ]
    doc.build(story)


def _generate_debt_factsheet(path: Path) -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    story = [
        Paragraph("Synthetic Debt Fund", styles["Title"]),
        Spacer(1, 8),
        Paragraph("FUND OVERVIEW:", styles["Heading2"]),
        Paragraph("Exit load: Nil", styles["Normal"]),
        Paragraph("Category: Debt - Short Duration", styles["Normal"]),
        Paragraph("Benchmark: Synthetic Debt Index", styles["Normal"]),
        Paragraph("Total expense ratio (Direct): 0.35%", styles["Normal"]),
        Paragraph("Minimum SIP: Rs 1,000", styles["Normal"]),
        Paragraph("Riskometer: Moderate", styles["Normal"]),
        Paragraph("Average maturity: 2.9 years", styles["Normal"]),
        Paragraph("Modified duration: 2.4 years", styles["Normal"]),
        Paragraph("Yield to maturity: 7.1%", styles["Normal"]),
        PageBreak(),
        Paragraph("Top holdings", styles["Heading2"]),
        Spacer(1, 6),
        Table(
            [
                ["Holding", "Weight (%)"],
                ["Synthetic Govt Bond 2030", "24.50"],
                ["Synthetic AAA Corp Bond A", "18.00"],
                ["Synthetic AAA Corp Bond B", "15.50"],
                ["Synthetic PSU Bond C", "12.00"],
            ],
            colWidths=[240, 120],
            style=_table_style(),
        ),
    ]
    doc.build(story)


def _generate_long_table(path: Path) -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    rows: list[list[str]] = [["Holding", "ISIN", "Weight (%)"]]
    for idx in range(1, 81):
        rows.append([f"Holding {idx:03d}", f"INF999L{idx:05d}", "1.25"])

    story = [
        Paragraph("Holdings detail", styles["Heading2"]),
        Paragraph(
            "Complete synthetic portfolio schedule listing 80 illustrative debt and equity instruments.",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Table(rows, colWidths=[170, 160, 100], repeatRows=1, style=_table_style()),
    ]
    doc.build(story)


def _write_expected_json(path: Path) -> None:
    expected = {
        "questions": [
            {
                "id": "q1_growth_exit_load",
                "query": "What is the exit load of Synthetic Growth Fund?",
                "scheme_code": None,
                "expected_reason": None,
                "expected_fixture": "synthetic-growth-factsheet.pdf",
                "expected_page": 1,
                "expected_substring": "365 days",
            },
            {
                "id": "q2_debt_expense_ratio",
                "query": "expense ratio of Synthetic Debt Fund",
                "scheme_code": None,
                "expected_reason": None,
                "expected_fixture": "synthetic-debt-factsheet.pdf",
                "expected_page": 1,
                "expected_substring": "0.35%",
            },
            {
                "id": "q3_debt_exit_load_filtered",
                "query": "exit load",
                "scheme_code": 999102,
                "expected_reason": None,
                "expected_fixture": "synthetic-debt-factsheet.pdf",
                "expected_page": 1,
                "expected_substring": "Nil",
                "excluded_fixture": "synthetic-growth-factsheet.pdf",
            },
            {
                "id": "q4_growth_top_holdings",
                "query": "top holdings of Synthetic Growth Fund",
                "scheme_code": None,
                "expected_reason": None,
                "expected_fixture": "synthetic-growth-factsheet.pdf",
                "expected_page": 2,
                "expected_chunk_type": "table",
                "expected_all_substrings": [
                    "Alpha Ltd",
                    "Beta Ltd",
                    "Gamma Ltd",
                    "Delta Ltd",
                    "Epsilon Ltd",
                ],
            },
            {
                "id": "q5_growth_aum",
                "query": "AUM of Synthetic Growth Fund",
                "scheme_code": None,
                "expected_reason": None,
                "expected_fixture": "synthetic-growth-factsheet.pdf",
                "expected_page": 1,
                "expected_substring": "1,234.56",
            },
            {
                "id": "q6_unrelated_tesla",
                "query": "Who is the CEO of Tesla?",
                "scheme_code": None,
                "expected_reason": "NO_RELEVANT_DOCUMENTS",
                "expected_passages_count": 0,
            },
            {
                "id": "q6b_unrelated_weather",
                "query": "weather in Paris",
                "scheme_code": None,
                "expected_reason": "NO_RELEVANT_DOCUMENTS",
                "expected_passages_count": 0,
            },
            {
                "id": "q7_no_documents",
                "query": "exit load of Synthetic Growth Fund",
                "no_documents": True,
                "expected_reason": "NO_DOCUMENTS",
                "expected_passages_count": 0,
            },
        ]
    }
    path.write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    growth_path = OUT_DIR / "synthetic-growth-factsheet.pdf"
    debt_path = OUT_DIR / "synthetic-debt-factsheet.pdf"
    long_path = OUT_DIR / "synthetic-long-table.pdf"
    expected_path = OUT_DIR / "expected.json"

    _generate_growth_factsheet(growth_path)
    _generate_debt_factsheet(debt_path)
    _generate_long_table(long_path)
    _write_expected_json(expected_path)

    for p in (growth_path, debt_path, long_path, expected_path):
        size = p.stat().st_size
        print(f"Generated {p.name}: {size} bytes")
        if p.suffix == ".pdf" and size >= 60 * 1024:
            raise RuntimeError(f"{p.name} exceeded 60 KB ({size} bytes)")


if __name__ == "__main__":
    main()

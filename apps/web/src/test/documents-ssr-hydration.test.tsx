import * as React from "react";
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";

import DocumentsPage from "@/app/(authenticated)/documents/page";
import { CitationsList } from "@/components/assistant/citations-list";

describe("Phase 8 Documents & Citations SSR Hydration Safety", () => {
  it("renders DocumentsPage to string without throwing", () => {
    const html = renderToString(<DocumentsPage />);
    expect(html).toContain("Fund Documents");
    expect(html).toContain("Search Uploaded Documents");
  });

  it("renders CitationsList to string without throwing", () => {
    const html = renderToString(
      <CitationsList
        citations={[
          {
            n: 1,
            document_id: "11111111-1111-1111-1111-111111111111",
            title: "Synthetic Growth",
            page: 1,
            section: "Overview",
            chunk_id: "22222222-2222-2222-2222-222222222222",
            snippet: "Exit load is 1%.",
            as_of_date: "2026-10-31",
          },
        ]}
        citationIssues={[{ code: "NO_CITATIONS", message: "missing" }]}
      />
    );
    expect(html).toContain("Sources");
    expect(html).toContain("answer does not cite the documents it used");
  });
});

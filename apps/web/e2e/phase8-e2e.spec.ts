import path from "node:path";
import { test, expect } from "@playwright/test";

const DOCS_FIXTURES_DIR = path.resolve(
  __dirname,
  "../../api/tests/fixtures/docs",
);

test.describe("Phase 8 Document RAG & Grounded Citations E2E Flow", () => {
  test("upload factsheets, search passages, cite in assistant, refuse out-of-scope, preserve snippets on delete", async ({
    page,
  }) => {
    const email = `e2e_rag_${Date.now()}@example.com`;
    const password = "Password123!";

    // 1. Register user
    await page.goto("/register");
    await page.fill('input[name="email"]', email);
    await page.fill('input[name="password"]', password);
    await page.getByLabel("Confirm Password").fill(password);
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 15000 });

    // 2. Navigate to Documents page
    await page.goto("/documents");
    await expect(page).toHaveURL(/\/documents/);
    await expect(page.getByText(/Fund Documents & Factsheets/i)).toBeVisible();

    await page.getByRole("button", { name: "Upload PDF factsheet" }).click();

    // 3. Reject non-PDF .txt renamed .pdf client/server cleanly
    await page.setInputFiles("#document-file-input", {
      name: "not-a-pdf.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("Plain text disguised as PDF"),
    });
    await page.fill("#doc-title", "Invalid Disguised PDF");
    await page.click('button:has-text("Upload & Index PDF")');
    await expect(page.getByTestId("upload-error-alert")).toBeVisible({
      timeout: 10000,
    });

    // Clear selected invalid file & upload Synthetic Growth + Debt Factsheets
    await page.setInputFiles(
      "#document-file-input",
      path.join(DOCS_FIXTURES_DIR, "synthetic-growth-factsheet.pdf"),
    );
    await page.fill("#doc-title", "Synthetic Growth Factsheet");
    await page.fill("#doc-as-of-date", "2026-10-31");
    await page.click('button:has-text("Upload & Index PDF")');

    await expect(
      page.getByRole("row", { name: /Synthetic Growth Factsheet/i }),
    ).toBeVisible({ timeout: 15000 });

    await page.getByRole("button", { name: "Upload PDF factsheet" }).click();
    await page.setInputFiles(
      "#document-file-input",
      path.join(DOCS_FIXTURES_DIR, "synthetic-debt-factsheet.pdf"),
    );
    await page.fill("#doc-title", "Synthetic Debt Factsheet");
    await page.fill("#doc-as-of-date", "2026-10-31");
    await page.click('button:has-text("Upload & Index PDF")');

    await expect(
      page.getByRole("row", { name: /Synthetic Debt Factsheet/i }),
    ).toBeVisible({ timeout: 15000 });

    // Wait for both rows to transition to Ready
    const growthRow = page.getByRole("row", {
      name: /Synthetic Growth Factsheet/i,
    });
    const debtRow = page.getByRole("row", {
      name: /Synthetic Debt Factsheet/i,
    });
    await expect(growthRow.getByText("Ready")).toBeVisible({ timeout: 25000 });
    await expect(debtRow.getByText("Ready")).toBeVisible({ timeout: 25000 });
    await expect(growthRow.getByText(/2p \//)).toBeVisible();

    // 4. Inspect chunks dialog for Growth Factsheet
    await growthRow.getByRole("button", { name: /Chunks/i }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect(page.getByRole("dialog")).toContainText(/365 days/i);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();

    // 5. Search directly on /documents
    await page.fill("#doc-search-query", "exit load");
    await page.locator("#doc-search-query").press("Enter");
    await expect(page.getByTestId("document-search-results")).toContainText(
      /365 days|Nil/i,
      { timeout: 15000 },
    );

    // 6. Navigate to /assistant and verify RAG Q&A + citations + refusal
    await page.getByRole("navigation", { name: "More sections" }).getByRole("link", { name: "AI Assistant" }).click();
    await expect(page).toHaveURL(/\/assistant/);
    await page.click('button:has-text("+ New Chat")');

    const chatBox = page.locator("textarea");
    await chatBox.fill(
      "What is the exit load of the Synthetic Growth Fund in the factsheet?",
    );
    await chatBox.press("Enter");

    await expect(
      page.getByText(/Searched uploaded documents/i).first(),
    ).toBeVisible({ timeout: 20000 });
    await expect(page.getByTestId("assistant-citations")).toBeVisible({
      timeout: 20000,
    });
    await expect(page.getByTestId("assistant-citations")).toContainText(
      /Synthetic Growth Factsheet/i,
    );

    // Click citation to view snippet modal
    await page
      .getByTestId("assistant-citations")
      .getByRole("button")
      .first()
      .click();
    await expect(page.getByRole("dialog")).toContainText(/365 days/i);
    await page.keyboard.press("Escape");

    // 7. Ask out-of-scope question -> refusal with no Sources added on that reply
    await chatBox.fill("Show me the factsheet for Tesla");
    await chatBox.press("Enter");
    await expect(page.getByText(/could not find/i)).toBeVisible({
      timeout: 20000,
    });

    // 8. Return to /documents, delete Growth Factsheet
    await page.goto("/documents");
    await expect(page).toHaveURL(/\/documents/);
    const growthRowAgain = page.getByRole("row", {
      name: /Synthetic Growth Factsheet/i,
    });
    await growthRowAgain
      .getByRole("button", { name: /Delete Synthetic Growth Factsheet/i })
      .click();
    await page.getByRole("button", { name: /^Delete document$/i }).click();
    await expect(growthRowAgain).toBeHidden({ timeout: 15000 });

    // 9. Return to /assistant -> stored citation snippet survives document deletion
    await page.getByRole("navigation", { name: "More sections" }).getByRole("link", { name: "AI Assistant" }).click();
    await expect(page).toHaveURL(/\/assistant/);
    await expect(page.getByTestId("assistant-citations")).toBeVisible({
      timeout: 15000,
    });
    await page
      .getByTestId("assistant-citations")
      .getByRole("button")
      .first()
      .click();
    await expect(page.getByRole("dialog")).toContainText(/365 days/i);
  });
});

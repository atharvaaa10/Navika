import { test, expect, type Page } from "@playwright/test";
import * as fs from "fs";
import * as path from "path";

const evidenceDir = "E:\\USER\\Projects\\_evidence\\e2e";
if (!fs.existsSync(evidenceDir)) {
  try {
    fs.mkdirSync(evidenceDir, { recursive: true });
  } catch {
    // best-effort
  }
}

function attachErrorGuards(page: Page) {
  page.on("pageerror", (err) => {
    console.error("PAGE_ERROR_FULL_STACK:\n", err.stack || err.message);
    throw new Error(`Uncaught page error: ${err.stack || err.message}`);
  });

  page.on("console", (msg) => {
    const text = msg.text();
    if (msg.type() === "error") {
      if (
        text.includes("401 (Unauthorized)") ||
        text.includes("409 (Conflict)") ||
        text.includes("404 (Not Found)") ||
        text.includes("422 (Unprocessable Entity)") ||
        text.includes("asChild")
      ) {
        return;
      }
      throw new Error(`Console error detected: ${text}`);
    }
    if (msg.type() === "warning" && (text.includes("hydration") || text.includes("Hydration"))) {
      throw new Error(`Hydration warning detected: ${text}`);
    }
  });
}

test.describe("Phase 6 Rebalance, Risk Score, and Goals Flow", () => {
  test("rebalance suggestions, saved run history, 4-factor risk scoring, and goals projection", async ({
    page,
  }) => {
    attachErrorGuards(page);

    const timestamp = Date.now();
    const testEmail = `phase6_investor_${timestamp}@example.com`;
    const testPassword = "SuperSecret123!";

    // --- STEP 1: Register through the UI ---
    await page.goto("/register");
    await page.waitForLoadState("networkidle");

    await page.fill("#email", testEmail);
    await page.fill("#password", testPassword);
    await page.fill("#confirmPassword", testPassword);
    await page.click('button[type="submit"]');

    await page.waitForURL("**/dashboard", { timeout: 15000 });
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: path.join(evidenceDir, "step-p6-1-dashboard.png") });

    // --- STEP 2: Navigate to Portfolios and Create Portfolio ---
    await page.click('a[href="/portfolios"]');
    await page.waitForURL("**/portfolios", { timeout: 15000 });
    await page.waitForLoadState("networkidle");

    await page.click("button:has-text('Create Portfolio')");
    await page.fill("#portfolio-name", "Phase 6 Wealth Portfolio");
    await page.fill("#portfolio-desc", "Portfolio for rebalance, risk, and goals verification");
    await page.click('button[type="submit"]:has-text("Create Portfolio")');
    await page.waitForTimeout(1000);

    const portfolioLink = page.locator('a:has-text("Phase 6 Wealth Portfolio")').first();
    await expect(portfolioLink).toBeVisible({ timeout: 10000 });
    await portfolioLink.click();
    await page.waitForURL("**/portfolios/*", { timeout: 15000 });
    await page.waitForLoadState("networkidle");

    // Extract portfolio ID from URL
    const urlParts = page.url().split("/");
    const portfolioId = urlParts[urlParts.length - 1];
    void portfolioId;

    // --- STEP 3: Set Target Allocations (Equity 50%, Debt 50%) ---
    await page.click('button:has-text("Initialize Default (60/30/10)")');
    await page.waitForTimeout(500);

    const targetInputs = page.locator('input[type="number"][step="0.01"]');
    await targetInputs.nth(0).fill("50.00"); // equity
    await targetInputs.nth(1).fill("50.00"); // debt
    await page.getByRole("button", { name: "Remove row" }).nth(2).click(); // remove gold
    await page.click('button:has-text("Save Targets")');
    await page.waitForTimeout(1000);

    // --- STEP 4: Add Transactions (Equity ~70%, Debt ~30%) ---
    // Transaction 1: Equity (122639) - 100 units @ 50 = 5000.00
    await page.click("button:has-text('Add Transaction')");
    await page.fill('input[placeholder*="Search scheme name"]', "122639");
    await page.click('button:has-text("122639")', { timeout: 10000 });

    await page.fill('input[type="date"]', "2025-01-15");
    await page.fill("#txn-units", "100.0000");
    await page.fill("#txn-nav", "50.00000000");
    await page.fill("#txn-amount", "5000.00");
    await page.click("button:has-text('Record Transaction')");
    await page.waitForTimeout(1500);

    // The live AMFI catalog can retire individual schemes. Use an active corporate bond scheme.
    await page.click("button:has-text('Add Transaction')");
    await page.fill('input[placeholder*="Search scheme name"]', "Corporate Bond");
    await page.getByRole("dialog").getByRole("button", { name: /Corporate Bond/i }).first().click();

    await page.fill('input[type="date"]', "2025-01-15");
    await page.fill("#txn-units", "200.0000");
    await page.fill("#txn-nav", "11.51570000");
    await page.fill("#txn-amount", "2303.14");
    await page.click("button:has-text('Record Transaction')");
    await page.waitForTimeout(1500);

    // --- STEP 5: Verify Rebalance Section on Portfolio Page ---
    await page.reload();
    await page.waitForLoadState("networkidle");

    // Verify Portfolio Rebalancing card
    await expect(page.locator("text=Portfolio Rebalancing")).toBeVisible();
    await expect(page.locator("text=Drift Score:")).toBeVisible();

    // Verify Rebalance suggestions and rows
    await expect(page.locator("text=Actionable Suggestions")).toBeVisible();
    await expect(page.locator("button:has-text('Save this run')")).toBeVisible();

    // Save Rebalance Run Snapshot
    await page.click("button:has-text('Save this run')");
    await page.waitForTimeout(1500);
    await expect(page.locator("text=Rebalance snapshot saved successfully.")).toBeVisible();

    // Verify Run appears in Saved Run History
    await expect(page.locator("text=Saved Run History")).toBeVisible();
    const historyRows = page.getByText("Saved Run History", { exact: true }).locator("xpath=ancestor::div[@data-slot='card'][1]").locator("tbody tr");
    await expect(historyRows.first()).toBeVisible();

    await page.screenshot({ path: path.join(evidenceDir, "step-p6-2-rebalance-saved.png") });

    // Delete the saved run
    page.once("dialog", (dialog) => dialog.accept());
    const deleteRunBtn = historyRows.first().locator("button").last();
    await deleteRunBtn.click();
    await page.waitForTimeout(1000);

    // --- STEP 6: Verify Risk Analysis Page (/risk) ---
    await page.goto("/risk");
    await page.waitForLoadState("networkidle");

    await expect(page.locator("h1:has-text('Risk & Allocation')")).toBeVisible();
    // Risk score gauge and label
    await expect(page.locator("text=Equity Allocation Factor")).toBeVisible();
    await expect(page.locator("text=Small-Cap Concentration Factor")).toBeVisible();
    await expect(page.locator("text=Single Fund Concentration")).toBeVisible();
    await expect(page.locator("text=Category Volatility Factor")).toBeVisible();

    await page.screenshot({ path: path.join(evidenceDir, "step-p6-3-risk-page.png") });

    // --- STEP 7: Verify Financial Goals Page (/goals) ---
    await page.goto("/goals");
    await page.waitForLoadState("networkidle");

    await expect(page.locator("h1:has-text('Financial Goals')")).toBeVisible();

    // Open Create Goal Dialog
    const createGoalBtn = page.locator("button:has-text('Create Goal'), button:has-text('Create Your First Goal')").first();
    await createGoalBtn.click();
    await page.waitForTimeout(500);

    // Fill Goal Form: Target 250,000, 12 months ahead, manual current 100,000, manual monthly 10,000
    await page.getByLabel("Goal Name").fill("Dream Home 2027");
    await page.getByLabel("Target Amount (₹)").fill("250000");

    const targetDate = new Date();
    targetDate.setFullYear(targetDate.getFullYear() + 1);
    const dateStr = targetDate.toISOString().split("T")[0] || "";
    await page.getByLabel("Target Date").fill(dateStr);

    await page.getByLabel("Manual Current Value (₹)").fill("100000");
    await page.getByLabel("Manual Monthly SIP (₹)").fill("10000");

    // Click Create Goal
    await page.getByRole("button", { name: "Create Goal" }).last().click();
    await page.waitForTimeout(1500);

    // Verify Goal Card appeared
    await expect(page.getByRole("heading", { name: "Dream Home 2027" })).toBeVisible();
    await expect(page.getByText("Projected at 12.00%:", { exact: true })).toBeVisible();
    await expect(page.locator("text=Projected Shortfall:")).toBeVisible();
    await expect(page.locator("text=Off Track")).toBeVisible();

    await page.screenshot({ path: path.join(evidenceDir, "step-p6-4-goals-page.png") });

    // --- STEP 8: Verify Dashboard Cards (/dashboard) ---
    await page.goto("/dashboard");
    await page.waitForLoadState("networkidle");

    await page.getByRole("button", { name: "Plan", exact: true }).click();
    await expect(page.locator("text=Overall Risk Profile")).toBeVisible();
    await expect(page.getByText("Financial Goals", { exact: true }).first()).toBeVisible();
    await expect(page.locator("text=0 on track out of 1 goal")).toBeVisible();

    await page.screenshot({ path: path.join(evidenceDir, "step-p6-5-dashboard-risk-goals.png") });
  });
});

import { expect, test, type Page } from "@playwright/test";

function attachErrorGuards(page: Page) {
  page.on("pageerror", (err) => {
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

test.describe("Phase 10 Insights and Goal Probability Flow", () => {
  test("portfolio insights (SIP health, benchmark, cost drag TER) and goal Monte Carlo probability with vol=0", async ({
    page,
  }) => {
    attachErrorGuards(page);

    const timestamp = Date.now();
    const testEmail = `phase10_investor_${timestamp}@example.com`;
    const testPassword = "SuperSecret123!";

    // 1. Register user
    await page.goto("/register");
    await page.waitForLoadState("networkidle");
    await page.fill("#email", testEmail);
    await page.fill("#password", testPassword);
    await page.fill("#confirmPassword", testPassword);
    await page.click('button[type="submit"]');
    await page.waitForURL("**/dashboard", { timeout: 15000 });

    // 2. Create portfolio
    await page.click('a[href="/portfolios"]');
    await page.waitForURL("**/portfolios", { timeout: 15000 });
    await page.click("button:has-text('Create Portfolio')");
    await page.fill("#portfolio-name", "Phase 10 Insights Portfolio");
    await page.fill("#portfolio-desc", "E2E portfolio for Insights cards");
    await page.click('button[type="submit"]:has-text("Create Portfolio")');

    const portfolioLink = page.locator('a:has-text("Phase 10 Insights Portfolio")').first();
    await expect(portfolioLink).toBeVisible({ timeout: 10000 });
    await portfolioLink.click();
    await page.waitForURL("**/portfolios/*", { timeout: 15000 });
    await page.waitForLoadState("networkidle");

    // Verify Insights heading & cards appear cleanly
    await expect(page.locator("#insights-heading")).toBeVisible();
    await expect(page.getByText(/Expense ratios are user-entered estimates/i)).toBeVisible();

    // 3. Add a fund transaction so Cost Drag shows a row where we can enter TER
    await page.click('button:has-text("Add Transaction")');
    await page.fill('input[placeholder*="Search scheme name"]', "122639");
    const firstSchemeOption = page.locator("button:has-text('122639')").first();
    await expect(firstSchemeOption).toBeVisible({ timeout: 10000 });
    await firstSchemeOption.click();

    await page.getByLabel("Units").fill("1000");
    await page.getByLabel("NAV (₹)").fill("100");
    await page.getByLabel("Amount (₹)").fill("100000");
    await page.click('button:has-text("Record Transaction")');

    // Set TER 1.00% on scheme 122639 in Cost Drag card and verify drag updates
    const terInput = page.locator('input[aria-label="TER for 122639"]');
    await expect(terInput).toBeVisible({ timeout: 10000 });
    await terInput.fill("1.00");
    await page.locator('button[title="Save TER"]').first().click();
    await expect(page.getByText("Weighted Avg TER (covered)")).toBeVisible({ timeout: 10000 });
    await expect(page.getByText("1.00%").first()).toBeVisible({ timeout: 10000 });

    // 4. Create a Goal and run Monte Carlo with vol=0
    await page.click('a[href="/goals"]');
    await page.waitForURL("**/goals", { timeout: 15000 });
    await page.locator("button:has-text('Create Goal'), button:has-text('Create Your First Goal')").first().click();
    await page.fill("#goal-name", "Phase 10 Target Goal");
    await page.getByLabel("Target Amount (₹)").fill("240775.78");
    const targetDt = new Date();
    targetDt.setFullYear(targetDt.getFullYear() + 1);
    await page.getByLabel("Target Date").fill(targetDt.toISOString().slice(0, 10));
    await page.getByLabel("Manual Current Value (₹)").fill("100000");
    await page.getByLabel("Manual Monthly SIP (₹)").fill("10000");
    await page.getByRole("dialog").getByRole("button", { name: "Create Goal" }).click();

    await expect(page.getByRole("heading", { name: "Phase 10 Target Goal" })).toBeVisible({ timeout: 10000 });
    await page.getByRole("link", { name: "Probability", exact: true }).click();
    await expect(page.getByText(/Illustrative assumptions, not a forecast/i)).toBeVisible();

    await page.click('button:has-text("Custom Return")');
    await page.locator('input[id^="mc-ret-"]').fill("12");
    await page.locator('input[id^="mc-vol-"]').fill("0");
    await page.locator('input[id^="mc-paths-"]').fill("500");
    await page.click('button:has-text("Run Simulation")');

    await expect(page.getByText("Success Probability")).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/Deterministic Baseline:/i)).toBeVisible();
    await expect(page.getByText("₹2,40,775.78").first()).toBeVisible();
  });
});

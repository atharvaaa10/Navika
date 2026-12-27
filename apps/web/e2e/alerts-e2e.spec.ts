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
        text.includes("422 (Unprocessable Content)") ||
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

test.describe("Phase 11 Alerts & Notifications E2E Flow", () => {
  test("creates drift rule, triggers check now, deduplicates repeat checks, marks read, and rejects SSRF webhook URL", async ({
    page,
  }) => {
    attachErrorGuards(page);

    const timestamp = Date.now();
    const testEmail = `phase11_alerts_${timestamp}@example.com`;
    const testPassword = "SuperSecret123!";

    // 1. Register user
    await page.goto("/register");
    await page.waitForLoadState("networkidle");
    await page.fill("#email", testEmail);
    await page.fill("#password", testPassword);
    await page.fill("#confirmPassword", testPassword);
    await page.click('button[type="submit"]');
    await page.waitForURL("**/dashboard", { timeout: 15000 });
    await page.waitForLoadState("networkidle");

    // Hold the initial empty portfolio response until after creating the portfolio.
    // The post-create refresh must supersede that earlier read.
    let releaseInitialList!: () => void;
    let initialListCaptured!: () => void;
    const holdInitialList = new Promise<void>((resolve) => { releaseInitialList = resolve; });
    const initialListReady = new Promise<void>((resolve) => { initialListCaptured = resolve; });
    let interceptInitialList = true;
    await page.route("**/api/v1/portfolios", async (route) => {
      if (!interceptInitialList || route.request().method() !== "GET") return route.continue();
      interceptInitialList = false;
      const original = await route.fetch();
      initialListCaptured();
      await holdInitialList;
      await route.fulfill({ response: original });
    });

    // 2. Create portfolio, set targets (60/30/10), and buy equity fund (100% equity => 40% drift)
    await page.click('a[href="/portfolios"]');
    await page.waitForURL("**/portfolios", { timeout: 15000 });
    await initialListReady;
    await page.getByRole("button", { name: "Create Portfolio", exact: true }).first().click();
    await page.fill("#portfolio-name", "Phase 11 Alerts Portfolio");
    await page.fill("#portfolio-desc", "E2E portfolio for alert evaluation");
    await page.click('button[type="submit"]:has-text("Create Portfolio")');

    const portfolioLink = page.locator('a:has-text("Phase 11 Alerts Portfolio")').first();
    try {
      await expect(portfolioLink).toBeVisible({ timeout: 10000 });
    } finally {
      releaseInitialList();
    }
    await portfolioLink.click();
    await page.waitForURL("**/portfolios/*", { timeout: 15000 });
    await page.waitForLoadState("networkidle");

    await page.click('button:has-text("Initialize Default (60/30/10)")');
    await page.waitForTimeout(400);
    await page.click('button:has-text("Save Targets")');
    await page.waitForTimeout(800);

    await page.click('button:has-text("Add Transaction")');
    await page.fill('input[placeholder*="Search scheme name"]', "122639");
    const firstSchemeOption = page.locator("button:has-text('122639')").first();
    await expect(firstSchemeOption).toBeVisible({ timeout: 10000 });
    await firstSchemeOption.click();

    await page.getByLabel("Units").fill("100");
    await page.getByLabel("NAV (₹)").fill("50");
    await page.getByLabel("Amount (₹)").fill("5000");
    await page.click('button:has-text("Record Transaction")');
    await page.waitForTimeout(1000);

    // 3. Navigate to /alerts & check header bell starts at 0
    await page.getByRole("navigation", { name: "Main navigation" }).getByText("More", { exact: true }).click();
    await page.getByRole("link", { name: "Alerts", exact: true }).click();
    await page.waitForURL("**/alerts", { timeout: 15000 });
    await page.waitForLoadState("networkidle");
    const bellCount = page.getByTestId("notification-bell-count");
    await expect(bellCount).toHaveText("0", { timeout: 10000 });

    // 4. Create DRIFT_ABOVE rule at 5.00%
    await page.getByRole("tab", { name: /^Rules/i }).click();
    await page.getByRole("button", { name: /^Create Rule$/i }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.fill("#alert-threshold-input", "5.00");
    await page.getByRole("dialog").getByRole("button", { name: /^Create Rule$/i }).click();
    await expect(page.getByText("DRIFT_ABOVE")).toBeVisible({ timeout: 10000 });

    // 5. Evaluate manually -> creates 1 notification & updates bell badge to 1
    await page.getByRole("button", { name: /Check now/i }).click();
    await expect(page.getByText(/Evaluated 1 rule\(s\): 1 opened/i)).toBeVisible({ timeout: 10000 });
    await expect(bellCount).toHaveText("1", { timeout: 10000 });

    // 6. View notification and mark read -> drops badge back to 0
    await page.getByRole("tab", { name: /^Notifications/i }).click();
    await expect(page.getByText(/Phase 11 Alerts Portfolio/i).first()).toBeVisible({
      timeout: 10000,
    });
    await page.getByRole("button", { name: /Mark read/i }).first().click();
    await expect(bellCount).toHaveText("0", { timeout: 10000 });

    // 7. Repeat Check now immediately -> deduplicated (0 opened, 0 notifications, badge stays 0)
    await page.getByRole("button", { name: /Check now/i }).click();
    await expect(
      page.getByText(/Evaluated 1 rule\(s\): 0 opened, 0 re-notified, 0 resolved/i),
    ).toBeVisible({ timeout: 10000 });
    await expect(bellCount).toHaveText("0");

    // 8. Channels tab: submit disallowed http:// loopback URL -> readable SSRF rejection
    await page.getByRole("tab", { name: /^Channels/i }).click();
    await page.fill("#webhook-url-input", "http://127.0.0.1:9999/hook");
    await page.getByRole("button", { name: /Add Webhook/i }).click();
    await expect(page.getByText(/not allowed|loopback|blocked|https/i).first()).toBeVisible({
      timeout: 10000,
    });
  });
});

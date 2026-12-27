import * as fs from "node:fs";
import * as path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.TOUR_EVIDENCE_DIR || "E:\\USER\\Projects\\_evidence\\e2e\\tour";

interface TourTracker {
  authenticated: boolean;
  pageErrors: string[];
  consoleErrors: string[];
  consoleWarnings: string[];
  networkFailures: string[];
}

function attachStrictGuards(page: Page): TourTracker {
  const tracker: TourTracker = {
    authenticated: false,
    pageErrors: [],
    consoleErrors: [],
    consoleWarnings: [],
    networkFailures: [],
  };

  page.on("pageerror", (err) => {
    tracker.pageErrors.push(err.stack || err.message);
  });

  page.on("console", (msg) => {
    const type = msg.type();
    const text = msg.text();
    if (type === "error") {
      // Allow only the initial unauthenticated /auth/refresh check on /register
      if (!tracker.authenticated && text.includes("401 (Unauthorized)")) {
        return;
      }
      tracker.consoleErrors.push(text);
    } else if (type === "warning") {
      tracker.consoleWarnings.push(text);
    }
  });

  page.on("requestfailed", (req) => {
    tracker.networkFailures.push(
      `FAILED ${req.method()} ${req.url()}: ${req.failure()?.errorText || "unknown"}`,
    );
  });

  page.on("response", (res) => {
    const status = res.status();
    const url = res.url();
    if (status >= 400) {
      if (
        !tracker.authenticated &&
        url.includes("/api/v1/auth/refresh") &&
        status === 401
      ) {
        return;
      }
      tracker.networkFailures.push(
        `HTTP ${status} ${res.request().method()} ${url}`,
      );
    }
  });

  return tracker;
}

async function assertNoOverlayAndScreenshot(
  page: Page,
  tracker: TourTracker,
  filename: string,
): Promise<void> {
  await page.waitForLoadState("networkidle");
  // Check Next.js dev/runtime overlays and React error fallbacks
  const overlayCount = await page
    .locator(
      '[data-nextjs-dialog-header="true"], [data-nextjs-dialog], nextjs-portal [role="dialog"]',
    )
    .count();
  expect(overlayCount, `Next.js error overlay present on ${page.url()}`).toBe(
    0,
  );

  const bodyText = await page.locator("body").innerText();
  expect(
    bodyText,
    `Unexpected Application error text on ${page.url()}`,
  ).not.toContain("Application error:");
  expect(bodyText.trim().length, `Blank page on ${page.url()}`).toBeGreaterThan(
    20,
  );

  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, filename),
    fullPage: true,
  });

  expect(tracker.pageErrors, `Page errors on ${page.url()}`).toEqual([]);
  expect(tracker.consoleErrors, `Console errors on ${page.url()}`).toEqual([]);
  expect(tracker.consoleWarnings, `Console warnings on ${page.url()}`).toEqual(
    [],
  );
  expect(
    tracker.networkFailures,
    `Unexpected network failures on ${page.url()}`,
  ).toEqual([]);
}

test.describe("Full Authenticated Page Tour", () => {
  test("visits every authenticated route and portfolio section cleanly without console warnings or failed requests", async ({
    page,
  }) => {
    test.setTimeout(90 * 1000);
    const tracker = attachStrictGuards(page);

    const timestamp = Date.now();
    const email = `e2e_tour_${timestamp}@example.com`;
    const password = "SuperSecret123!";

    // 1. Register -> Dashboard
    await page.goto("/register");
    await page.waitForLoadState("networkidle");
    await page.fill("#email", email);
    await page.fill("#password", password);
    await page.fill("#confirmPassword", password);
    await page.click('button[type="submit"]');
    await page.waitForURL("**/dashboard", { timeout: 15000 });
    tracker.authenticated = true;

    await assertNoOverlayAndScreenshot(
      page,
      tracker,
      "01-dashboard-initial.png",
    );

    // 2. Funds directory + Fund detail (122639)
    await page.click('a[href="/funds"]');
    await page.waitForURL("**/funds", { timeout: 15000 });
    await expect(
      page.getByRole("heading", { name: /Mutual Funds/i }).first(),
    ).toBeVisible({
      timeout: 10000,
    });
    await assertNoOverlayAndScreenshot(page, tracker, "02-funds.png");

    await page
      .getByPlaceholder("Search by fund name, AMFI scheme code, or ISIN...")
      .fill("122639");
    const fundLink = page.locator('a[href="/funds/122639"]').first();
    await expect(fundLink).toBeVisible({ timeout: 10000 });
    await fundLink.click();
    await page.waitForURL("**/funds/122639", { timeout: 15000 });
    await expect(page.getByText(/122639/).first()).toBeVisible({
      timeout: 10000,
    });
    await assertNoOverlayAndScreenshot(page, tracker, "03-fund-detail.png");

    // 3. Portfolios list -> create portfolio
    await page.click('a[href="/portfolios"]');
    await page.waitForURL("**/portfolios", { timeout: 15000 });
    await page.click("button:has-text('Create Portfolio')");
    await page.fill("#portfolio-name", "Tour Verification Portfolio");
    await page.fill("#portfolio-desc", "E2E full route tour portfolio");
    await page.click('button[type="submit"]:has-text("Create Portfolio")');

    const portfolioLink = page
      .locator('a:has-text("Tour Verification Portfolio")')
      .first();
    await expect(portfolioLink).toBeVisible({ timeout: 10000 });
    await assertNoOverlayAndScreenshot(page, tracker, "04-portfolios.png");

    // 4. Portfolio detail: set targets & add buy transaction so every section renders populated UI
    await portfolioLink.click();
    await page.waitForURL("**/portfolios/*", { timeout: 15000 });
    await page.waitForLoadState("networkidle");

    await page.click('button:has-text("Initialize Default (60/30/10)")');
    await page.waitForTimeout(300);
    await page.click('button:has-text("Save Targets")');
    await page.waitForLoadState("networkidle");

    await page.click('button:has-text("Add Transaction")');
    await page.fill('input[placeholder*="Search scheme name"]', "122639");
    const firstSchemeOption = page.locator("button:has-text('122639')").first();
    await expect(firstSchemeOption).toBeVisible({ timeout: 10000 });
    await firstSchemeOption.click();
    await page.getByLabel("Units").fill("100");
    await page.getByLabel("NAV (₹)").fill("50");
    await page.getByLabel("Amount (₹)").fill("5000");
    await page.click('button:has-text("Record Transaction")');
    await page.waitForLoadState("networkidle");

    // Assert every portfolio detail section is visible cleanly
    await expect(page.getByText(/Target Allocation/i).first()).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByText(/Holdings/i).first()).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByText(/Rebalancing/i).first()).toBeVisible({
      timeout: 10000,
    });
    await expect(
      page.getByText(/Systematic Investment Plans|SIPs/i).first(),
    ).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByText(/Import/i).first()).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByText(/Transaction/i).first()).toBeVisible({
      timeout: 10000,
    });
    await expect(page.locator("#insights-heading")).toBeVisible({
      timeout: 10000,
    });

    await assertNoOverlayAndScreenshot(
      page,
      tracker,
      "05-portfolio-detail.png",
    );
    await page.locator("#insights-heading").scrollIntoViewIfNeeded();
    await assertNoOverlayAndScreenshot(
      page,
      tracker,
      "06-portfolio-detail-insights.png",
    );

    // 5. Revisit Dashboard now that holdings exist
    await page
      .getByRole("navigation", { name: "Mutual Funds sections" })
      .getByRole("link", { name: "Manager", exact: true })
      .click();
    await page.waitForURL("**/dashboard", { timeout: 15000 });
    await expect(
      page.getByRole("heading", { name: "Top Holdings" }),
    ).toBeVisible();
    await assertNoOverlayAndScreenshot(
      page,
      tracker,
      "07-dashboard-populated.png",
    );

    const desktopViewport = page.viewportSize()!;
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(
      page.getByRole("navigation", { name: "Mutual Funds sections" }),
    ).toBeInViewport();
    await page.evaluate(() =>
      window.scrollTo(0, document.documentElement.scrollHeight),
    );
    await expect(
      page.getByRole("navigation", { name: "Mutual Funds sections" }),
    ).toBeInViewport();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await page.evaluate(() => window.scrollTo(0, 0));
    await assertNoOverlayAndScreenshot(page, tracker, "07b-manager-mobile.png");
    await page.getByRole("button", { name: "Ask Navika" }).click();
    await expect(
      page.getByRole("dialog", { name: "Ask Navika" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Close assistant" }).click();
    await expect(
      page.getByRole("button", { name: "Ask Navika" }),
    ).toBeFocused();
    await page.setViewportSize(desktopViewport);

    // 6. Goals
    await page.click('a[href="/goals"]');
    await page.waitForURL("**/goals", { timeout: 15000 });
    await assertNoOverlayAndScreenshot(page, tracker, "08-goals.png");

    // 7. Risk
    await page.click('a[href="/risk"]');
    await page.waitForURL("**/risk", { timeout: 15000 });
    await assertNoOverlayAndScreenshot(page, tracker, "09-risk.png");

    // 8. Assistant
    await page.getByRole("button", { name: "Ask Navika" }).click();
    await page.getByRole("button", { name: "New chat", exact: true }).click();
    const draft = "How are my investments allocated?";
    const composer = page.getByRole("textbox", {
      name: "Message Navika Assistant",
    });
    await composer.fill(draft);
    await page.getByRole("link", { name: "Open full assistant" }).click();
    await page.waitForURL("**/assistant", { timeout: 15000 });
    await expect(composer).toHaveValue(draft);
    await expect(
      page.getByRole("heading", { name: "Chats", exact: true }),
    ).toBeVisible({ timeout: 10000 });
    await assertNoOverlayAndScreenshot(page, tracker, "10-assistant.png");

    // 9. Documents
    await page
      .getByRole("navigation", { name: "More sections" })
      .getByRole("link", { name: "Documents" })
      .click();
    await page.waitForURL("**/documents", { timeout: 15000 });
    await expect(
      page.getByText(/Fund Documents & Factsheets/i).first(),
    ).toBeVisible({
      timeout: 10000,
    });
    await assertNoOverlayAndScreenshot(page, tracker, "11-documents.png");

    // 10. Alerts (Notifications + Rules + Channels tabs)
    await page
      .getByRole("navigation", { name: "More sections" })
      .getByRole("link", { name: "Alerts" })
      .click();
    await page.waitForURL("**/alerts", { timeout: 15000 });
    await page.getByRole("tab", { name: /^Rules/i }).click();
    await page.getByRole("tab", { name: /^Channels/i }).click();
    await page.getByRole("tab", { name: /^Notifications/i }).click();
    await assertNoOverlayAndScreenshot(page, tracker, "12-alerts.png");
  });
});

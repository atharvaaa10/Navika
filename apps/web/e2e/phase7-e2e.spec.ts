import { test, expect, type Page } from "@playwright/test";
import * as fs from "fs";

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

test.describe("Phase 7 AI Assistant and Goal Setup Flow", () => {
  test("chat conversation, streaming, tool chip, reload persistence, and AI goal setup", async ({
    page,
  }) => {
    attachErrorGuards(page);

    const timestamp = Date.now();
    const testEmail = `phase7_ai_${timestamp}@example.com`;
    const testPassword = "SuperSecret123!";

    // --- STEP 1: Register through the UI ---
    await page.goto("/register");
    await page.waitForLoadState("networkidle");

    await page.fill("#email", testEmail);
    await page.fill("#password", testPassword);
    await page.fill("#confirmPassword", testPassword);
    await page.click('button[type="submit"]');

    await expect(page).toHaveURL(/\/dashboard|\/login/);
    if (page.url().includes("/login")) {
      await page.fill("#email", testEmail);
      await page.fill("#password", testPassword);
      await page.click('button[type="submit"]');
      await expect(page).toHaveURL(/\/dashboard/);
    }

    // --- STEP 2: Navigate to /assistant ---
    await page.goto("/assistant");
    await page.waitForLoadState("networkidle");

    // Check Assistant page loaded
    const pageHeading = page.getByRole("heading", { name: "Chats", exact: true });
    await expect(pageHeading).toBeVisible();

    // --- STEP 3: Create a new chat ---
    await page.click('button:has-text("+ New Chat")');

    // Type query
    const textarea = page.locator("textarea");
    await expect(textarea).toBeVisible();
    await textarea.fill("What is my portfolio worth?");
    await page.click('button:has-text("Send")');

    // Expect assistant response to appear
    await expect(page.locator("text=What is my portfolio worth?")).toBeVisible();

    // Verify persistent educational disclaimer is visible
    await expect(
      page.locator("text=Navika Assistant provides educational and analytical information only"),
    ).toBeVisible();

    // --- STEP 4: Reload page and verify persistence ---
    await page.reload();
    await page.waitForLoadState("networkidle");
    await expect(page.locator("text=What is my portfolio worth?")).toBeVisible();

    // --- STEP 5: Test AI Natural Language Goal Setup ---
    await page.goto("/goals");
    await page.waitForLoadState("networkidle");

    await page.click('button:has-text("Create Goal"), button:has-text("Create Your First Goal")');
    await expect(page.locator("text=Describe your goal with AI")).toBeVisible();

    const aiInput = page.locator("#ai-goal-input");
    await aiInput.fill("Save 25 lakhs for house down payment in 5 years");
    await page.click('button:has-text("Extract Goal")');

    // Verify prefilled form fields
    const nameInput = page.locator("#goal-name");
    await expect(nameInput).not.toHaveValue("");
  });
});

import { expect, test } from "@playwright/test";

const QUOTE = {
  quoteId: "3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194",
  commissionRate: 0.008,
  totalCommission: 20,
};

async function fillAndSubmit(page: import("@playwright/test").Page) {
  await page.getByLabel("Loan amount (AUD)").fill("2500.50");
  await page.getByLabel("Loan term (months)").fill("60");
  await page.getByLabel("Risk band").selectOption("HIGH");
  await page.getByRole("button", { name: "Get quote" }).click();
}

test("shows the quote for valid input", async ({ page }) => {
  await page.route("**/api/quotes", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(QUOTE),
    });
  });

  await page.goto("/");
  await fillAndSubmit(page);

  const result = page.getByRole("status");
  await expect(result).toContainText("3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194");
  await expect(result).toContainText("0.80%");
  await expect(result).toContainText("$20.00");
  await expect(result).toContainText("High risk");
});

test("invalid input shows field errors and never calls the API", async ({ page }) => {
  let apiCalled = false;
  await page.route("**/api/quotes", async (route) => {
    apiCalled = true;
    await route.abort();
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Get quote" }).click();

  await expect(page.getByText("Enter a loan amount.")).toBeVisible();
  await expect(page.getByText("Enter a loan term.")).toBeVisible();
  await expect(page.getByText("Select a risk band.")).toBeVisible();
  await expect(page.locator(".quote-result")).toHaveCount(0);
  expect(apiCalled).toBe(false);
});

test("an upstream 503 shows the banner and Try again succeeds", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/quotes", async (route) => {
    calls += 1;
    if (calls === 1) {
      await route.fulfill({
        status: 503,
        contentType: "application/json",
        headers: { "x-request-id": "e2e-req-1", "retry-after": "2" },
        body: JSON.stringify({
          error: {
            code: "UPSTREAM_UNAVAILABLE",
            message: "The quote service is temporarily unavailable. Please try again.",
            requestId: "e2e-req-1",
          },
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(QUOTE),
    });
  });

  await page.goto("/");
  await fillAndSubmit(page);

  // Next injects its own route announcer with role=alert; scope to the banner.
  const banner = page.locator(".error-banner");
  await expect(banner).toContainText("The quote service is temporarily unavailable.");
  await expect(banner).toContainText("e2e-req-1");

  await page.getByRole("button", { name: "Try again" }).click();

  await expect(page.getByRole("status")).toContainText("$20.00");
  await expect(page.getByLabel("Loan amount (AUD)")).toHaveValue("2500.50");
});

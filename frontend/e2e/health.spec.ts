import { test, expect } from "@playwright/test";

test("loads the compose frontend and reaches its versioned backend", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Complex Constraints. Simple Schedules." }),
  ).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("Services ready");
  await expect(page.getByText("Available", { exact: true })).toHaveCount(2);

  const refresh = page.getByLabel("Auto-refresh every (seconds)");
  await refresh.fill("2");
  await page.getByRole("button", { name: "Apply interval" }).click();
  await expect(page.getByRole("alert")).toHaveText("Enter at least 5 seconds.");

  await refresh.fill("5");
  await page.getByRole("button", { name: "Apply interval" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);

  const response = page.waitForResponse((result) => result.url().endsWith("/api/v1/health/ready"));
  await page.getByRole("button", { name: "Refresh now" }).click();
  expect((await response).ok()).toBe(true);
});

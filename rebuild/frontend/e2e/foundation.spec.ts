import { expect, test } from "@playwright/test";

test("renders the Persian RTL shell and reaches PostgreSQL readiness through the API", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "fa-IR");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(
    page.getByRole("heading", { name: "سامانه زمان‌بندی دانشگاه" }),
  ).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("سامانه آماده است");
  const refreshed = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/health/ready"),
  );
  await page.getByRole("button", { name: "بررسی دوباره" }).click();
  expect((await refreshed).status()).toBe(200);
});

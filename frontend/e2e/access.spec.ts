import { randomUUID } from "node:crypto";
import { test, expect } from "@playwright/test";

test("opens account access and requests a password reset over the same origin", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Account access" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  await page.getByRole("button", { name: "Forgot password" }).click();
  await page.getByLabel("Email").fill(`browser-${randomUUID()}@example.com`);
  await page.getByRole("button", { name: "Request reset code" }).click();
  await expect(page.getByRole("heading", { name: "Set new password" })).toBeVisible();
  await expect(page.getByRole("status")).toHaveText(
    "If the account exists, a reset code will be sent to that address.",
  );
  await expect(page.getByLabel("Reset code")).toBeVisible();
});

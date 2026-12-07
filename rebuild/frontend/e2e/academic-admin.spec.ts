import { expect, test } from "@playwright/test";

test("the Persian admin form submits a validated catalog command and shows field errors", async ({
  page,
}) => {
  const tenant = "00000000-0000-4000-8000-000000000001";
  const root = `/api/v1/universities/${tenant}/admin`;
  await page.route("**/api/v1/auth/session", async (route) => {
    await route.fulfill({ json: { csrf_token: "synthetic-browser-csrf" } });
  });
  await page.route(`**${root}/catalogs`, async (route) => {
    await route.fulfill({
      json: [
        {
          key: "faculties",
          title: "دانشکده‌ها",
          fields: {
            code: { type: "str", required: true, reference: null },
            name: { type: "str", required: true, reference: null },
          },
          read_only: false,
        },
      ],
    });
  });
  await page.route(`**${root}/catalogs/faculties**`, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: [] });
      return;
    }
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers()["x-csrf-token"]).toBe(
      "synthetic-browser-csrf",
    );
    expect(route.request().postDataJSON()).toEqual({
      values: { code: "DUP", name: "دانشکده نمونه" },
    });
    await route.fulfill({ status: 409, json: { code: "duplicate_record" } });
  });
  await page.goto("/admin");
  await expect(
    page.getByRole("heading", { name: "مدیریت داده‌های دانشگاه" }),
  ).toBeVisible();
  await page.getByLabel("شناسه دانشگاه").fill(tenant);
  await page.getByRole("button", { name: "ورود به مدیریت" }).click();
  await page.getByLabel("فهرست داده‌ها").selectOption("faculties");
  await page.getByLabel("کد", { exact: true }).fill("DUP");
  await page.getByLabel("نام", { exact: true }).fill("دانشکده نمونه");
  await page.getByRole("button", { name: "ذخیره" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "رکوردی با همین مشخصات وجود دارد.",
  );
});

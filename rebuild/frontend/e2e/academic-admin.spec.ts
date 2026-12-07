import { expect, test } from "@playwright/test";

test("calendar generation submits the reviewed preview fingerprint", async ({
  page,
}) => {
  const tenant = "00000000-0000-4000-8000-000000000003";
  const calendar = "00000000-0000-4000-8000-000000000004";
  const base = `/api/v1/universities/${tenant}/admin`;
  const occurrencePath = `${base}/calendars/${calendar}/occurrences`;
  const fingerprint = "a".repeat(64);
  await page.route("**/api/v1/auth/session", async (route) => {
    await route.fulfill({ json: { csrf_token: "synthetic-browser-csrf" } });
  });
  await page.route(`**${base}/catalogs`, async (route) => {
    await route.fulfill({
      json: [
        {
          key: "academic_calendars",
          title: "تقویم‌های آموزشی",
          read_only: false,
          fields: {},
        },
      ],
    });
  });
  await page.route(`**${base}/excel/templates`, async (route) => {
    await route.fulfill({ json: [] });
  });
  await page.route(`**${base}/catalogs/academic_calendars**`, async (route) => {
    await route.fulfill({
      json: [{ id: calendar, revision: 1, title: "تقویم نمونه" }],
    });
  });
  await page.route(`**${occurrencePath}/preview`, async (route) => {
    await route.fulfill({
      json: {
        timezone: "Asia/Tehran",
        fingerprint,
        problems: [],
        omitted: [],
        coverage: [],
        occurrences: [
          {
            session_id: calendar,
            component_id: tenant,
            academic_date: "2026-09-07",
            source_date: "2026-09-07",
            starts_at: "2026-09-07T08:00:00Z",
            ends_at: "2026-09-07T09:00:00Z",
          },
        ],
      },
    });
  });
  await page.route(`**${occurrencePath}/generate`, async (route) => {
    expect(route.request().postDataJSON()).toEqual({ fingerprint });
    expect(route.request().headers()["x-csrf-token"]).toBe(
      "synthetic-browser-csrf",
    );
    await route.fulfill({
      json: { created: 1, updated: 0, archived: 0, unchanged: 0 },
    });
  });
  await page.goto("/admin");
  await page.getByLabel("شناسه دانشگاه").fill(tenant);
  await page.getByRole("button", { name: "ورود به مدیریت" }).click();
  await page.getByLabel("فهرست داده‌ها").selectOption("academic_calendars");
  await page.getByRole("button", { name: "تقویم نمونه" }).click();
  await page.getByRole("button", { name: "پیش‌نمایش جلسه‌ها" }).click();
  await expect(page.getByText("Asia/Tehran")).toBeVisible();
  await page.getByRole("button", { name: "ثبت جلسه‌های تاریخ‌دار" }).click();
  await expect(page.getByRole("status")).toContainText("ایجاد 1");
});

test("the workbook preview shows valid and invalid rows and offers the error report", async ({
  page,
}) => {
  const tenant = "00000000-0000-4000-8000-000000000002";
  const root = `/api/v1/universities/${tenant}/admin`;
  await page.route("**/api/v1/auth/session", async (route) => {
    await route.fulfill({ json: { csrf_token: "synthetic-browser-csrf" } });
  });
  await page.route(`**${root}/catalogs`, async (route) => {
    await route.fulfill({
      json: [
        { key: "professors", title: "استادان", fields: {}, read_only: false },
      ],
    });
  });
  await page.route(`**${root}/catalogs/professors**`, async (route) => {
    await route.fulfill({ json: [] });
  });
  await page.route(`**${root}/excel/templates`, async (route) => {
    await route.fulfill({
      json: [
        {
          key: "professors",
          catalog: "professors",
          title: "استادان",
          version: 1,
          filters: {},
          exportable: true,
        },
      ],
    });
  });
  await page.route(
    `**${root}/excel/imports/preview?template=professors`,
    async (route) => {
      expect(route.request().headers()["x-workbook-name"]).toBe(
        "professors.xlsx",
      );
      await route.fulfill({
        json: {
          status: "invalid",
          applied: 0,
          report_id: "synthetic-report",
          issues: [{ row: 3, field: "code", code: "duplicate_record" }],
          rows: [
            { row: 2, valid: true, values: { code: "P1" } },
            { row: 3, valid: false, values: { code: "P1" } },
          ],
        },
      });
    },
  );
  await page.goto("/admin");
  await page.getByLabel("شناسه دانشگاه").fill(tenant);
  await page.getByRole("button", { name: "ورود به مدیریت" }).click();
  await page.getByLabel("فهرست داده‌ها").selectOption("professors");
  await page.getByLabel("فایل اکسل").setInputFiles({
    name: "professors.xlsx",
    mimeType:
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: Buffer.from("synthetic browser fixture"),
  });
  await page.getByRole("button", { name: "پیش‌نمایش" }).click();
  await expect(
    page.getByText("ردیف 2 · معتبر", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByText("ردیف 3 · نامعتبر", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "دریافت گزارش خطا" }),
  ).toHaveAttribute("href", `${root}/excel/reports/synthetic-report`);
  await expect(page.getByRole("button", { name: /تأیید و ثبت/ })).toHaveCount(
    0,
  );
});

test("the Persian admin form submits a validated catalog command and shows field errors", async ({
  page,
}) => {
  const tenant = "00000000-0000-4000-8000-000000000001";
  const root = `/api/v1/universities/${tenant}/admin`;
  await page.route("**/api/v1/auth/session", async (route) => {
    await route.fulfill({ json: { csrf_token: "synthetic-browser-csrf" } });
  });
  await page.route(`**${root}/excel/templates`, async (route) => {
    await route.fulfill({ json: [] });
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

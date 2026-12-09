import { readFile } from "node:fs/promises";

import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const manifest = process.env.SCHEDORA_BROWSER_FIXTURE;
type Fixture = {
  university: string;
  semester: string;
  calendar: string;
  revision: string;
  draftRevision: string;
  ownerEmail: string;
  studentEmail: string;
  password: string;
  courseTitle: string;
};

test.skip(!manifest, "Requires the disposable browser acceptance fixture");

test("Persian keyboard, validation, calendar and exports use the live APIs", async ({
  page,
  baseURL,
}, testInfo) => {
  test.setTimeout(60_000);
  const data = JSON.parse(await readFile(manifest!, "utf8")) as Fixture;
  const checkAccessibility = async () => {
    const audit = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(
      audit.violations.map(({ id, nodes }) => ({
        id,
        targets: nodes.map((node) => node.target),
      })),
    ).toEqual([]);
  };
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "fa-IR");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "رفتن به محتوای اصلی" }),
  ).toBeFocused();
  await expect(
    page.getByRole("link", { name: "رفتن به محتوای اصلی" }),
  ).toHaveCSS("outline-width", "3px");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await checkAccessibility();

  await page.getByRole("link", { name: "مدیریت داده‌ها" }).click();
  await page.locator('[name="university"]').fill(data.university);
  await page.getByLabel("رایانامه").fill(data.ownerEmail);
  await page.getByLabel("گذرواژه").fill(data.password);
  await page.getByLabel("گذرواژه").press("Enter");
  const catalog = page.getByRole("combobox").first();
  await catalog.selectOption("courses");
  const department = page.locator("#catalog-department_id");
  await department.fill("00000000-0000-0000-0000-000000000001");
  await page.locator("#catalog-code").fill("BROWSER-CHECK");
  await page.locator("#catalog-title").fill("آزمون");
  await page.locator("#catalog-academic_credits").fill("۲٫۵");
  await page.getByRole("button", { name: "ذخیره", exact: true }).press("Enter");
  await expect(page.getByRole("alert")).toContainText(
    "شناسه مرجع معتبر یا در دسترس نیست",
  );
  await expect(department).toBeFocused();
  await expect(department).toHaveAttribute("aria-invalid", "true");
  await expect(department).toHaveAccessibleDescription(
    "شناسه مرجع معتبر یا در دسترس نیست.",
  );
  await checkAccessibility();
  await page.getByRole("button", { name: data.courseTitle }).click();
  await page
    .getByRole("button", { name: "بایگانی", exact: true })
    .press("Enter");
  const dialog = page.getByRole("dialog", { name: "بایگانی رکورد" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: "انصراف" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  await catalog.selectOption("academic_calendars");
  await page.getByRole("button", { name: data.calendar }).click();
  await page.getByRole("button", { name: "پیش‌نمایش جلسه‌ها" }).press("Enter");
  await expect(
    page.locator('time[datetime="2026-09-07"]').first(),
  ).toContainText("شهریور");
  await expect(page.getByText("Asia/Tehran", { exact: true })).toBeVisible();

  await page.goto(
    `/scheduling/editor?university=${data.university}&semester=${data.semester}&revision=${data.draftRevision}`,
  );
  await page.getByRole("button", { name: "بازکردن پیش‌نویس" }).press("Enter");
  await expect(
    page.getByRole("heading", { name: "برنامهٔ فعلی" }),
  ).toBeVisible();
  await page.getByRole("combobox").first().selectOption({ index: 1 });
  await page.getByLabel("تاریخ شمسی", { exact: true }).fill("۱۴۰۴/۰۱/۰۱");
  await page.getByLabel("ساعت", { exact: true }).fill("۰۹:۳۰");
  await page.getByLabel("دلیل ویرایش").fill("آزمون ورودی فارسی");
  const previewed = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith("/draft/preview"),
  );
  await page
    .getByRole("button", { name: "پیش‌نمایش و اعتبارسنجی" })
    .press("Enter");
  const preview = await previewed;
  expect(preview.request().postDataJSON().changes[0].starts_at).toBe(
    "2025-03-21T09:30:00Z",
  );
  expect(preview.status()).toBe(200);
  expect((await preview.json()).accepted).toBe(false);
  const session = await page.request.get("/api/v1/auth/session");
  const { csrf_token } = await session.json();
  const signedOut = await page.request.post("/api/v1/auth/logout", {
    headers: { Origin: baseURL!, "X-CSRF-Token": csrf_token },
  });
  expect(signedOut.status()).toBe(204);
  const signIn = await page.request.post("/api/v1/auth/login", {
    headers: { Origin: baseURL! },
    data: { email: data.studentEmail, password: data.password },
  });
  expect(signIn.status()).toBe(200);
  await page.goto(
    `/scheduling/reports?university=${data.university}&semester=${data.semester}`,
  );
  await page.getByRole("button", { name: "دریافت نسخه‌ها" }).press("Enter");
  await expect(page.getByLabel("نسخهٔ انتشار")).toHaveValue(data.revision);
  await page.getByRole("button", { name: "نمایش گزارش" }).press("Enter");
  await expect(page.getByRole("status")).toContainText(
    "گزارش نسخهٔ انتخاب‌شده آماده است.",
  );
  const region = page.getByRole("region", { name: "جدول گزارش" });
  await expect(region.getByRole("columnheader").first()).toHaveText("درس");
  const course = region.getByRole("cell", { name: data.courseTitle }).first();
  await expect(course.locator("bdi")).toHaveText(data.courseTitle);
  await expect(
    region.locator('time[datetime="2026-09-07"]').first(),
  ).toContainText("شهریور");
  await expect(
    region.getByText("Asia/Tehran", { exact: true }).first(),
  ).toBeVisible();
  await region.focus();
  await expect(region).toBeFocused();
  expect(
    await region
      .getByRole("row")
      .nth(1)
      .evaluate((row) => row.getBoundingClientRect().height),
  ).toBeLessThan(140);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(
    await page.evaluate(() => document.documentElement.clientWidth),
  );
  await checkAccessibility();
  const screenshot = testInfo.outputPath("persian-report.png");
  await page.screenshot({ path: screenshot, fullPage: false });
  await testInfo.attach("persian-report", {
    path: screenshot,
    contentType: "image/png",
  });

  for (const [format, signature] of [
    ["pdf", "%PDF"],
    ["xlsx", "PK"],
  ]) {
    await page.getByLabel("قالب خروجی").selectOption(format);
    const started = page.waitForEvent("download");
    await page.getByRole("button", { name: "دریافت فایل" }).press("Enter");
    const download = await started;
    expect(download.suggestedFilename()).toContain(data.revision);
    const bytes = await readFile((await download.path())!);
    expect(bytes.subarray(0, signature.length).toString()).toBe(signature);
    if (testInfo.project.name === "desktop") {
      const path = testInfo.outputPath(`persian-report.${format}`);
      await download.saveAs(path);
      await testInfo.attach(`persian-report.${format}`, {
        path,
        contentType:
          format === "pdf"
            ? "application/pdf"
            : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });
    }
  }
});

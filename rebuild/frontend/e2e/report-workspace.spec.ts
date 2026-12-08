import { expect, test } from "@playwright/test";

test("pins the personal report to a published revision and exports the same selection", async ({
  page,
}) => {
  const university = "00000000-0000-0000-0000-000000000001";
  const term = "00000000-0000-0000-0000-000000000002";
  const revision = "00000000-0000-0000-0000-000000000003";
  const base = `**/universities/${university}/semesters/${term}/scheduling/reports`;
  await page.route(base + "/versions?*", async (route) =>
    route.fulfill({
      json: [
        {
          revision_id: revision,
          active: true,
          published_at: "2026-09-07T08:00:00Z",
        },
      ],
    }),
  );
  await page.route(base + "?*", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("kind")).toBe("student");
    expect(query.get("revision_id")).toBe(revision);
    expect(query.has("target_id")).toBe(false);
    await route.fulfill({
      json: {
        revision_id: revision,
        rows: [{ course: "آزمایشگاه نمونه" }],
        summary: { visible_meetings: 1 },
      },
    });
  });
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route(base + "/exports", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      kind: "student",
      format: "json",
      revision_id: revision,
      target_id: null,
    });
    expect(route.request().headers()["x-csrf-token"]).toBe("synthetic");
    await route.fulfill({ json: { revision_id: revision } });
  });
  await page.goto(
    `/scheduling/reports?university=${university}&semester=${term}`,
  );
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await expect(page.getByLabel("شناسهٔ هدف (اختیاری)")).toHaveCount(0);
  await page.getByRole("button", { name: "دریافت نسخه‌ها" }).click();
  await page.getByRole("button", { name: "نمایش گزارش" }).click();
  await expect(
    page.getByRole("cell", { name: "آزمایشگاه نمونه" }),
  ).toBeVisible();
  await page.getByLabel("قالب خروجی").selectOption("json");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "دریافت فایل" }).click();
  expect((await download).suggestedFilename()).toBe(
    `schedora-student-${revision}.json`,
  );
});

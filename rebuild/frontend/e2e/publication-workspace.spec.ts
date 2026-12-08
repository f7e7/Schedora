import { expect, test } from "@playwright/test";

test("shows publication blockers, activates the exact revision and displays delivery status", async ({
  page,
}) => {
  const tenant = "00000000-0000-0000-0000-000000000001";
  const semester = "00000000-0000-0000-0000-000000000002";
  const publication = "00000000-0000-0000-0000-000000000003";
  const revision = "00000000-0000-0000-0000-000000000004";
  const submission = "00000000-0000-0000-0000-000000000005";
  const composite = "00000000-0000-0000-0000-000000000006";
  const revised = "00000000-0000-0000-0000-000000000007";
  const base = `**/universities/${tenant}/semesters/${semester}/scheduling/publications`;
  const command = {
    submission_id: submission,
    revision_id: revision,
    expected_active_id: null,
  };
  let blocked = true;
  let activated = false;
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic-csrf" } }),
  );
  await page.route(base, async (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toEqual(command);
      expect(route.request().headers()["x-csrf-token"]).toBe("synthetic-csrf");
      activated = true;
      return route.fulfill({ status: 201, json: { id: publication } });
    }
    return route.fulfill({
      json: {
        active_id: activated ? publication : null,
        history: activated
          ? [
              {
                id: publication,
                revision_id: revision,
                created_at: "2026-09-07T08:00:00Z",
              },
            ]
          : [],
      },
    });
  });
  await page.route(base + "/approved", async (route) =>
    route.fulfill({
      json: [{ submission_id: submission, revision_id: revision }],
    }),
  );
  await page.route(base + "/readiness", async (route) => {
    expect(route.request().postDataJSON()).toEqual(command);
    if (blocked) {
      blocked = false;
      return route.fulfill({
        status: 409,
        json: { code: "publication_policy_missing" },
      });
    }
    return route.fulfill({ json: { eligible: true } });
  });
  await page.route(base + "/notification-status", async (route) =>
    route.fulfill({ json: { delivered: 1 } }),
  );
  await page.route(base + "/amendments", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      composite_id: composite,
      revision_id: revised,
      expected_active_id: publication,
      reason: "جابه‌جایی جلسهٔ آینده",
    });
    await route.fulfill({
      status: 201,
      json: { affected: [{ occurrence_id: revised }] },
    });
  });
  await page.goto(
    `/scheduling/publication?university=${tenant}&semester=${semester}&composite=${composite}&revision=${revised}`,
  );
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await page.getByRole("button", { name: "دریافت وضعیت و سابقه" }).click();
  await page.getByRole("button", { name: "دریافت آخرین تأیید" }).click();
  const preview = page.getByRole("button", { name: "بررسی آمادگی" });
  const activate = page.getByRole("button", { name: "فعال‌سازی انتشار" });
  await preview.click();
  await expect(page.getByRole("alert")).toContainText("سیاست مصوب انتشار");
  await expect(activate).toBeDisabled();
  await preview.click();
  await expect(activate).toBeEnabled();
  await activate.click();
  await expect(page.getByRole("status")).toContainText(
    "نسخهٔ تأییدشده منتشر شد",
  );
  await expect(
    page.getByRole("heading", { name: "اصلاحیهٔ جلسات آینده" }),
  ).toBeVisible();
  await page.getByLabel("دلیل اصلاحیه").fill("جابه‌جایی جلسهٔ آینده");
  await page.getByRole("button", { name: "ثبت اصلاحیه" }).click();
  await expect(page.getByRole("status")).toContainText(
    "اصلاحیه برای ۱ جلسه ثبت شد",
  );
  await page.getByRole("button", { name: "دریافت وضعیت تحویل" }).click();
  await expect(page.getByText("تحویل‌شده ۱")).toBeVisible();
});

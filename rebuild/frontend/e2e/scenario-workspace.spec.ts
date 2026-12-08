import { expect, test } from "@playwright/test";

test("creates a what-if case and compares a verified expanded repair in Persian", async ({
  page,
}) => {
  const id = "00000000-0000-0000-0000-000000000001";
  const placement = {
    occurrence_id: id,
    space_id: id,
    starts_at: "2026-09-07T08:00:00Z",
  };
  const draft = {
    id,
    expires_at: "2026-12-15T08:00:00Z",
    proposed_changes: { label: "سناریوی آزمایشی" },
    evidence: null,
  };
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route("**/revisions/*/scenarios", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON().rooms).toEqual([
      { occurrence_id: id, space_id: id },
    ]);
    await route.fulfill({ status: 201, json: draft });
  });
  await page.route("**/scenarios/*/repair", async (route) => {
    expect(route.request().headers()["x-csrf-token"]).toBe("synthetic");
    await route.fulfill({
      json: {
        ...draft,
        evidence: {
          outcome: "verified",
          reason: "validated_complete_witness",
          minimum_proven: false,
          preserved_elapsed: [],
          solver_version: "test",
          attempts: [
            {
              scope: "expanded",
              native_status: "FEASIBLE",
              model_digest: "digest",
              cost: 1,
              lower_bound: 0,
            },
          ],
          comparison: {
            original: [placement],
            proposed: [placement],
            moved_occurrences: [id],
            base_required_minutes: 60,
            scenario_required_minutes: 60,
            base_match_score: { overall: "50" },
            scenario_match_score: { overall: "60" },
            match_score_delta: "10",
          },
        },
      },
    });
  });
  await page.goto(
    `/scheduling/scenarios?university=${id}&semester=${id}&revision=${id}`,
  );
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await page.getByLabel("نام سناریو").fill("سناریوی آزمایشی");
  await page.getByLabel("تغییر مستقیم").selectOption("room");
  await page.getByLabel("شناسهٔ جلسه").fill(id);
  await page.getByLabel("شناسهٔ اتاق جایگزین").fill(id);
  await page.getByRole("button", { name: "ایجاد سناریو" }).click();
  await page.getByRole("button", { name: "اجرای ترمیم" }).click();
  await expect(
    page.getByRole("heading", { name: "مقایسه و شواهد ترمیم" }),
  ).toBeVisible();
  await expect(
    page.getByText("ترمیم کامل و مستقل اعتبارسنجی شد."),
  ).toBeVisible();
  await page.getByText("شواهد حل‌گر").click();
  await expect(page.getByText(/دامنهٔ گسترش‌یافته/)).toBeVisible();
  await expect(
    page.getByText("کمترین تغییر در دامنهٔ ثبت‌شده اثبات شد."),
  ).toHaveCount(0);
});

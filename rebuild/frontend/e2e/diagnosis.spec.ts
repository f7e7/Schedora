import { expect, test } from "@playwright/test";

test("shows scoped diagnostic evidence in Persian RTL", async ({ page }) => {
  const id = "00000000-0000-0000-0000-000000000001";
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route("**/scheduling/jobs/*/diagnosis", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers()["x-csrf-token"]).toBe("synthetic");
    await route.fulfill({
      json: {
        status: "proven",
        job_id: id,
        attempt_id: id,
        snapshot_id: id,
        snapshot_digest: "snapshot-hash",
        model_digest: "frozen-model-hash",
        original_native_status: "INFEASIBLE",
        solver_version: "test",
        policy_versions: {},
        policy_budgets: {},
        next_investigation_fa: "رکوردهای ارجاع‌شده را بررسی کنید.",
        probes: [
          {
            model_digest: "probe-hash",
            native_status: "INFEASIBLE",
            omitted: [],
          },
        ],
        items: [
          {
            classification: "proven_conflicting_evidence",
            constraint_id: "required_occurrence",
            source_ids: [id],
            probe_index: 0,
            explanation_fa: "پوشش جلسات الزامی امکان‌پذیر نیست.",
          },
        ],
      },
    });
  });
  await page.goto("/scheduling/diagnosis");
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await page.getByLabel("شناسه دانشگاه").fill(id);
  await page.getByLabel("شناسه نیم‌سال").fill(id);
  await page.getByLabel("شناسه اجرای حل‌گر").fill(id);
  await page.getByRole("button", { name: "بررسی شواهد" }).click();
  await expect(
    page.getByRole("heading", { name: "تعارض‌های اثبات‌شده" }),
  ).toBeVisible();
  await page.getByText("شواهد و رکوردهای منبع").click();
  await expect(page.getByText("probe-hash")).toBeVisible();
  await expect(
    page.getByText("رکوردهای ارجاع‌شده را بررسی کنید."),
  ).toBeVisible();
});

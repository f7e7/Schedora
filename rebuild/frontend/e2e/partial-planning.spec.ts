import { expect, test } from "@playwright/test";

test("explicit partial operation displays outstanding obligations in RTL", async ({
  page,
}) => {
  const id = "00000000-0000-0000-0000-000000000001";
  const request =
    "/api/v1/universities/" + id + "/semesters/" + id + "/scheduling";
  const baseJob = {
    id,
    mode: "partial",
    snapshot_id: id,
    snapshot_digest: "frozen",
    state: "queued",
    result: null,
  };
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route("**" + request + "/partial-plans", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ snapshot_id: id });
    expect(route.request().headers()["x-csrf-token"]).toBe("synthetic");
    await route.fulfill({ status: 202, json: baseJob });
  });
  const totals = [
    {
      record_id: id,
      required_minutes: 60,
      placed_minutes: 0,
      remaining_minutes: 60,
    },
  ];
  await page.route("**" + request + "/jobs/" + id, async (route) =>
    route.fulfill({
      json: {
        ...baseJob,
        state: "finished",
        result: {
          outcome: "OPTIMAL",
          termination_reason: "partial_minutes_optimal",
          model_digest: "model",
          solver_version: "test",
          validation: { valid: true, complete: false, validator_version: 1 },
          partial_plan: {
            remaining_minutes: 60,
            placements: [],
            unplaced: [
              {
                occurrence_id: id,
                required_minutes: 60,
                explanation_fa: "هیچ اتاق مجازی یافت نشد.",
              },
            ],
            by_component: totals,
            by_course: totals,
            policy_versions: {},
          },
        },
      },
    }),
  );
  await page.goto(
    `/scheduling/partial-planning?university=${id}&semester=${id}&snapshot=${id}`,
  );
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await page
    .getByRole("button", { name: "شروع صریح برنامه‌ریزی جزئی" })
    .click();
  await expect(page.getByRole("status")).toContainText("در صف");
  await page.getByRole("button", { name: "دریافت وضعیت اجرا" }).click();
  await expect(
    page.getByRole("heading", { name: "دقایق تماس باقی‌مانده" }),
  ).toBeVisible();
  await expect(page.getByText("۶۰ دقیقه", { exact: true })).toBeVisible();
  await expect(page.getByText(/هیچ اتاق مجازی یافت نشد/)).toBeVisible();
});

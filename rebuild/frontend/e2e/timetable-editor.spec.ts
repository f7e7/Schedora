import { expect, test } from "@playwright/test";

test("edits a draft with keyboard controls and displays a locked conflict", async ({
  page,
}) => {
  const id = "00000000-0000-0000-0000-000000000001";
  const room = "00000000-0000-0000-0000-000000000002";
  const placement = {
    occurrence_id: id,
    space_id: id,
    starts_at: "2026-09-07T08:00:00Z",
    ends_at: "2026-09-07T09:00:00Z",
  };
  const clean = {
    valid: true,
    complete: true,
    within_negotiable_budget: true,
    hard_violations: [],
    omissions: [],
  };
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route("**/revisions/*/draft", async (route) =>
    route.fulfill({
      json: {
        id,
        snapshot_id: id,
        snapshot_digest: "0".repeat(64),
        placements: [placement],
        validation: clean,
        locks: [
          {
            id,
            occurrence_id: id,
            revision_id: id,
            owner_id: id,
            revision: 1,
            lock_room: true,
            reason: "قفل آزمایشی",
          },
        ],
        history: [],
      },
    }),
  );
  await page.route("**/draft/preview", async (route) => {
    expect(route.request().headers()["x-csrf-token"]).toBe("synthetic");
    expect(route.request().postDataJSON().changes).toEqual([
      { occurrence_id: id, space_id: room },
    ]);
    await route.fulfill({
      json: {
        accepted: false,
        created: false,
        validation: {
          ...clean,
          valid: false,
          hard_violations: [
            {
              explanation_fa: "فضای آموزشی قفل‌شده تغییر کرده است.",
              occurrence_ids: [id],
            },
          ],
        },
        placements: [{ ...placement, space_id: room }],
        changes: [
          {
            occurrence_id: id,
            before: placement,
            after: { ...placement, space_id: room },
          },
        ],
      },
    });
  });
  await page.goto(
    `/scheduling/editor?university=${id}&semester=${id}&revision=${id}`,
  );
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await page.getByRole("button", { name: "بازکردن پیش‌نویس" }).press("Enter");
  await page.getByLabel("جلسهٔ مورد ویرایش").selectOption(id);
  await expect(page.getByRole("checkbox", { name: "اتاق" })).toBeChecked();
  await page.getByLabel("شناسهٔ اتاق جدید").fill(room);
  await page.getByLabel("دلیل ویرایش").fill("تغییر آزمایشی");
  await page
    .getByRole("button", { name: "پیش‌نمایش و اعتبارسنجی" })
    .press("Enter");
  await expect(
    page.getByText("فضای آموزشی قفل‌شده تغییر کرده است."),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "تاریخچهٔ نسخه" }),
  ).toBeVisible();
});

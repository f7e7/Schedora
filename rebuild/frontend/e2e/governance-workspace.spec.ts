import { expect, test } from "@playwright/test";

test("selects a department option, blocks a resource conflict and reviews an exact proposal", async ({
  page,
}) => {
  const id = "00000000-0000-0000-0000-000000000001";
  const revision = "00000000-0000-0000-0000-000000000002";
  const placement = {
    occurrence_id: id,
    starts_at: "2026-09-07T08:00:00Z",
    ends_at: "2026-09-07T09:00:00Z",
    space_id: id,
  };
  const selection = {
    department_id: id,
    revision_id: revision,
    alternative_id: id,
    version: 1,
    reason: "انتخاب آزمایشی",
  };
  const valid = {
    id,
    revision_id: revision,
    eligible: true,
    placements: [placement],
    selection_pins: [selection],
    coverage: {
      missing_departments: [],
      missing_occurrences: [],
      duplicate_occurrences: [],
    },
    validation: {
      valid: true,
      complete: true,
      within_negotiable_budget: true,
      hard_violations: [],
      negotiable_conflicts: [],
    },
  };
  let saved = false;
  let attempts = 0;
  let submission = false;
  await page.route("**/api/v1/auth/session", async (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route("**/governance/rounds/*/departments/*", async (route) =>
    route.fulfill({
      json: {
        selection: saved ? selection : null,
        history: saved ? [selection] : [],
        department_workload: [{ instructor_id: id, allocated_credits: "1" }],
        alternatives: [
          {
            id,
            revision_id: revision,
            rank: 1,
            placements: [placement],
            conflicts: [],
            university_match_score: "70",
            evidence: {
              native_status: "OPTIMAL",
              model_digest: "model",
              snapshot_digest: "snapshot",
            },
          },
        ],
      },
    }),
  );
  await page.route("**/selections", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      alternative_id: id,
      revision_id: revision,
      expected_version: 0,
      reason: "انتخاب آزمایشی",
    });
    saved = true;
    await route.fulfill({ status: 201, json: { selection } });
  });
  await page.route("**/governance/rounds/*/composites", async (route) => {
    attempts++;
    await route.fulfill({
      json:
        attempts === 1
          ? {
              ...valid,
              revision_id: null,
              eligible: false,
              validation: {
                ...valid.validation,
                valid: false,
                hard_violations: [
                  {
                    explanation_fa: "ظرفیت منبع مشترک کافی نیست.",
                    occurrence_ids: [id],
                  },
                ],
              },
            }
          : valid,
    });
  });
  await page.route("**/governance/submissions", async (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toEqual({
        composite_id: id,
        revision_id: revision,
      });
      submission = true;
      await route.fulfill({
        status: 201,
        json: { id, revision_id: revision, status: "submitted" },
      });
    } else {
      await route.fulfill({
        json: submission
          ? [{ id, revision_id: revision, status: "submitted" }]
          : [],
      });
    }
  });
  await page.route("**/governance/submissions/*", async (route) =>
    route.fulfill({
      json: {
        id,
        revision_id: revision,
        status: "submitted",
        composite: valid,
      },
    }),
  );
  await page.route("**/governance/submissions/*/decision", async (route) => {
    expect(route.request().headers()["x-csrf-token"]).toBe("synthetic");
    expect(route.request().postDataJSON()).toEqual({
      revision_id: revision,
      action: "request_revision",
      reason: "بازبینی آزمایشی",
    });
    await route.fulfill({
      status: 201,
      json: {
        id,
        revision_id: revision,
        status: "request_revision",
        composite: valid,
        decision: { action: "request_revision", reason: "بازبینی آزمایشی" },
      },
    });
  });
  await page.goto(
    `/scheduling/governance?university=${id}&semester=${id}&round=${id}&department=${id}`,
  );
  await expect(page.locator("main")).toHaveAttribute("dir", "rtl");
  await page.getByRole("button", { name: "دریافت گزینه‌ها" }).click();
  await page.getByLabel("گزینهٔ منتخب").selectOption(id);
  await page.getByLabel("دلیل انتخاب").fill("انتخاب آزمایشی");
  await page.getByRole("button", { name: "ثبت انتخاب گروه" }).click();
  await expect(page.getByText("انتخاب گروه ثبت شد.")).toBeVisible();

  await page.getByLabel("گردش‌کار").selectOption("global");
  await page.getByRole("button", { name: "ساخت و اعتبارسنجی ترکیب" }).click();
  await expect(page.getByText(/ظرفیت منبع مشترک کافی نیست/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "ارسال به ریاست دانشگاه" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "ساخت و اعتبارسنجی ترکیب" }).click();
  await page.getByRole("button", { name: "ارسال به ریاست دانشگاه" }).click();
  await expect(
    page.getByText(/پیشنهاد برای ریاست دانشگاه ارسال شد/),
  ).toBeVisible();

  await page.getByLabel("گردش‌کار").selectOption("president");
  await page.getByRole("button", { name: "دریافت پیشنهادها" }).click();
  await page.getByRole("button", { name: /بررسی پیشنهاد/ }).click();
  await page
    .getByLabel("تصمیم", { exact: true })
    .selectOption("request_revision");
  await page.getByLabel("دلیل تصمیم").fill("بازبینی آزمایشی");
  await page.getByRole("button", { name: "ثبت تصمیم برای همین نسخه" }).click();
  await expect(page.getByText(/دلیل تصمیم بازبینی آزمایشی/)).toBeVisible();
});

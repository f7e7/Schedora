import { readFile } from "node:fs/promises";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

type Fixture = {
  university: string;
  semester: string;
  department: string;
  otherDepartment: string;
  dashboardAccounts: Record<string, string>;
  dashboardInitialMetrics: Record<string, number>;
  dashboardFinalMetrics: Record<string, number>;
  availabilityUniversity: string;
  availabilitySemester: string;
  password: string;
  courseTitle: string;
};

const manifest = process.env.SCHEDORA_BROWSER_FIXTURE;
test.skip(!manifest, "Requires persisted dashboard actors");

const metrics = {
  university_admin: ["authorized_users", "کاربران فعال دانشگاه"],
  education_manager: ["effective_policies", "سیاست‌های مؤثر"],
  faculty_manager: ["published_meetings", "جلسه‌های منتشرشده"],
  department_manager: ["programs", "رشته‌های تحصیلی"],
  scheduling_operator: ["jobs", "اجراهای زمان‌بندی"],
  professor: ["published_meetings", "جلسه‌های منتشرشده"],
  student: ["published_meetings", "جلسه‌های منتشرشده"],
  auditor: ["publications", "انتشارها"],
  president: ["proposals", "پیشنهادهای بررسی"],
  publisher: ["publications", "انتشارها"],
  platform_admin: ["platform", "راه‌اندازی دانشگاه‌ها"],
} as const;

for (const [role, [metric, label]] of Object.entries(metrics)) {
  test(
    role + " uses live authorized data and responds to keyboard and viewport",
    async ({ page, baseURL }) => {
      const data = JSON.parse(await readFile(manifest!, "utf8")) as Fixture;
      const account = data.dashboardAccounts[role];
      expect(account).toBeTruthy();
      const session = await page.request.post("/api/v1/auth/login", {
        headers: { Origin: baseURL! },
        data: { email: account, password: data.password },
      });
      expect(session.status()).toBe(200);
      const base = "/api/v1/universities/" + data.university + "/dashboards/";
      const params = new URLSearchParams({
        university: data.university,
        semester: data.semester,
        role,
      });
      const api =
        role === "platform_admin"
          ? "/api/v1/dashboards"
          : base + role + "?semester_id=" + data.semester;
      const responsePromise = page.waitForResponse(
        (response) => new URL(response.url()).pathname === api.split("?")[0],
      );
      await page.goto("/dashboard?" + params);
      const response = await responsePromise;
      expect(response.status()).toBe(200);
      const projection = await response.json();
      if (role === "platform_admin") {
        expect(projection.universities).toEqual([]);
        expect(
          projection.platform.universities.some(
            (row: { university_id: string }) =>
              row.university_id === data.university,
          ),
        ).toBe(true);
        await expect(page.getByRole("heading", { name: label })).toBeVisible();
      } else {
        expect(projection.metrics[metric]).toBeGreaterThan(0);
        expect(data.dashboardFinalMetrics[role]).toBeGreaterThan(
          data.dashboardInitialMetrics[role],
        );
        await expect(
          page.getByText(label, { exact: true }).first(),
        ).toBeVisible();
        expect(projection.university_id).toBe(data.university);
        expect(projection.semester_id).toBe(data.semester);
        expect(projection.generated_at).toBeTruthy();
      }
      if (role === "student" || role === "professor") {
        await expect(
          page.getByText(data.courseTitle, { exact: true }).first(),
        ).toBeVisible();
        expect(projection.publication_id).toBeTruthy();
        expect(projection.sections.jobs).toBeUndefined();
      }
      if (role === "auditor") {
        await expect(
          page.getByRole("navigation", { name: "فرایندهای این نما" }),
        ).toHaveCount(0);
        expect(projection.links).toEqual([]);
      }
      if (role === "department_manager") {
        const forbidden = await page.request.get(
          base + role + "?department_id=" + data.otherDepartment,
        );
        expect(forbidden.status()).toBe(404);
        expect(
          projection.departments.map((row: { id: string }) => row.id),
        ).toEqual([data.department]);
        expect(projection.metrics.alternatives).toBeGreaterThan(0);
      }
      await expect(page.locator("html")).toHaveAttribute("lang", "fa-IR");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBe(true);
      await page.keyboard.press("Tab");
      await expect(
        page.getByRole("link", { name: "رفتن به محتوای اصلی" }),
      ).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("main")).toBeFocused();
      const violations = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();
      expect(
        violations.violations.map(({ id, nodes }) => ({
          id,
          targets: nodes.map((node) => node.target),
        })),
      ).toEqual([]);
      const forbiddenRole = role === "publisher" ? "president" : "publisher";
      expect((await page.request.get(base + forbiddenRole)).status()).toBe(404);
      params.set("role", forbiddenRole);
      await page.goto("/dashboard?" + params);
      await expect(page.getByRole("alert")).toContainText("دسترسی ندارید");
      await expect(
        page.getByRole("navigation", { name: "فرایندهای این نما" }),
      ).toHaveCount(0);
    },
  );
}

test("instructor submits a Persian availability window and sees the persisted count", async ({
  page,
  baseURL,
}, testInfo) => {
  test.skip(
    testInfo.project.name !== "desktop",
    "Mutates the shared synthetic instructor fixture once",
  );
  const data = JSON.parse(await readFile(manifest!, "utf8")) as Fixture;
  const session = await page.request.post("/api/v1/auth/login", {
    headers: { Origin: baseURL! },
    data: { email: data.dashboardAccounts.professor, password: data.password },
  });
  expect(session.status()).toBe(200);
  const api =
    "/api/v1/universities/" +
    data.availabilityUniversity +
    "/dashboards/professor?semester_id=" +
    data.availabilitySemester;
  const response = await page.request.get(api);
  expect(response.status()).toBe(200);
  const initial = await response.json();
  const term = initial.terms.find(
    (row: { id: string }) => row.id === data.availabilitySemester,
  );
  const day = new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    timeZone: "UTC",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(term.starts_on + "T00:00:00Z"));
  const params = new URLSearchParams({
    university: data.availabilityUniversity,
    semester: data.availabilitySemester,
    role: "professor",
  });
  await page.goto("/dashboard?" + params);
  await page.locator('[name="start_date"]').fill(day);
  await page.locator('[name="start_time"]').fill("۱۸:۴۵");
  await page.locator('[name="end_date"]').fill(day);
  await page.locator('[name="end_time"]').fill("۱۹:۰۰");
  const saved = page.waitForResponse(
    (response) =>
      response.request().method() === "PUT" &&
      response.url().endsWith("/me/availability"),
  );
  await page.getByRole("button", { name: "افزودن بازه" }).press("Enter");
  expect((await saved).status()).toBe(200);
  await expect
    .poll(async () => {
      const projection = await (await page.request.get(api)).json();
      return projection.metrics.availability_windows;
    })
    .toBe(initial.metrics.availability_windows + 1);
});

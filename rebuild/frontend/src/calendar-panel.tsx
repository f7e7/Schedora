import { useState } from "react";
import { academicDate, duration, number, utcOffset, zoned } from "./locale";

type Issue = {
  code: string;
  session_id: string | null;
  source_date: string | null;
};
type Plan = {
  timezone: string;
  fingerprint: string;
  occurrences: {
    session_id: string;
    component_id: string;
    academic_date: string;
    source_date: string;
    starts_at: string;
    ends_at: string;
  }[];
  omitted: Issue[];
  problems: Issue[];
  coverage: {
    component_id: string;
    required_minutes: number;
    recurring_minutes: number;
  }[];
};
type Totals = {
  created: number;
  updated: number;
  archived: number;
  unchanged: number;
};

const reasons: Record<string, string> = {
  holiday: "تعطیل رسمی",
  closure: "تعطیلی دانشگاه",
  nonworking_day: "روز غیرکاری",
  nonteaching_date: "تاریخ غیرآموزشی",
  cancelled: "جلسه لغو شده",
  ambiguous_local_time: "ساعت محلی دو بار رخ می‌دهد. نوبت ساعت را مشخص کنید.",
  nonexistent_local_time: "ساعت محلی در این تاریخ وجود ندارد.",
  occurrence_outside_term: "جلسه خارج از نیم‌سال است.",
  overlapping_teaching_weeks: "هفته‌های آموزشی هم‌پوشانی دارند.",
  overlapping_component: "جلسه‌های یک جزء آموزشی تداخل دارند.",
  overlapping_professor: "جلسه‌های استاد مشترک تداخل دارند.",
  invalid_custom_weeks: "هفته‌های انتخابی معتبر نیستند.",
  missing_teaching_weeks: "هفته‌های آموزشی را تعریف کنید.",
  exception_without_occurrence:
    "استثنا با هیچ جلسه‌ای در تاریخ اصلی مطابقت ندارد.",
  session_exceeds_slot: "مدت جلسه از بازه زمانی بیشتر است.",
  session_crosses_closed_date: "جلسه تا روز تعطیل یا غیرکاری ادامه دارد.",
  calendar_campus_mismatch: "پردیس تقویم و ارائه درس یکسان نیستند.",
  unqualified_occurrence: "صلاحیت یا حکم استاد تاریخ جلسات را پوشش نمی‌دهد.",
};

export default function CalendarPanel({
  path,
  headers,
  busy,
  perform,
  request,
}: {
  path: string;
  headers: Record<string, string>;
  busy: boolean;
  perform: (task: () => Promise<void>) => Promise<void>;
  request: <T>(path: string, options?: RequestInit) => Promise<T>;
}) {
  const [plan, setPlan] = useState<Plan>();
  const [totals, setTotals] = useState<Totals>();
  const [generated, setGenerated] = useState(false);
  function showIssues(issues: Issue[]) {
    return issues.map((issue, index) => (
      <li key={index}>
        {reasons[issue.code] ?? "پیکربندی تقویم یا جلسه را بررسی کنید."}
        {issue.source_date && (
          <>
            {" "}
            ·{" "}
            <time dateTime={issue.source_date}>
              {academicDate(issue.source_date)}
            </time>
          </>
        )}
        {issue.session_id && (
          <>
            {" "}
            · <code dir="ltr">{issue.session_id}</code>
          </>
        )}
      </li>
    ));
  }

  return (
    <section>
      <h2>جلسه‌های تاریخ‌دار نیم‌سال</h2>
      <button
        type="button"
        disabled={busy}
        onClick={() =>
          void perform(async () => {
            setPlan(await request<Plan>(`${path}/preview`));
            setGenerated(false);
            setTotals(undefined);
          })
        }
      >
        پیش‌نمایش جلسه‌ها
      </button>
      {plan && (
        <>
          <p>
            منطقه زمانی · <bdi>{plan.timezone}</bdi>
          </p>
          {plan.problems.length > 0 && (
            <ul role="alert">{showIssues(plan.problems)}</ul>
          )}
          {plan.omitted.length > 0 && (
            <>
              <h3>جلسه‌های لغوشده یا خارج از روزهای آموزشی</h3>
              <ul>{showIssues(plan.omitted)}</ul>
            </>
          )}
          {plan.coverage.length > 0 && (
            <>
              <h3>مقایسه دقایق آموزشی لازم و تولیدشده</h3>
              <ul>
                {plan.coverage.map((row) => (
                  <li key={row.component_id}>
                    لازم {duration(row.required_minutes)} · تولیدشده{" "}
                    {duration(row.recurring_minutes)} ·{" "}
                    <code dir="ltr">{row.component_id}</code>
                  </li>
                ))}
              </ul>
            </>
          )}
          <h3>جلسه‌های پیشنهادی · {number(plan.occurrences.length)}</h3>
          <ul className="batch-review">
            {plan.occurrences.map((row) => (
              <li key={`${row.session_id}:${row.source_date}`}>
                <time dateTime={row.academic_date}>
                  {academicDate(row.academic_date)}
                </time>{" "}
                · از{" "}
                <time dateTime={row.starts_at}>
                  {zoned(row.starts_at, plan.timezone, true)}
                </time>{" "}
                <bdi>{utcOffset(row.starts_at, plan.timezone)}</bdi>
                {" تا "}
                <time dateTime={row.ends_at}>
                  {zoned(row.ends_at, plan.timezone, true)}
                </time>{" "}
                <bdi>{utcOffset(row.ends_at, plan.timezone)}</bdi> ·{" "}
                <code dir="ltr">{row.component_id}</code>
              </li>
            ))}
          </ul>
          {!plan.problems.length && !generated && (
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void perform(async () => {
                  const result = await request<Totals>(`${path}/generate`, {
                    method: "POST",
                    headers,
                    body: JSON.stringify({ fingerprint: plan.fingerprint }),
                  });
                  setTotals(result);
                  setGenerated(true);
                })
              }
            >
              ثبت جلسه‌های تاریخ‌دار
            </button>
          )}
        </>
      )}
      {totals && (
        <p role="status">
          ایجاد {number(totals.created)} · به‌روزرسانی {number(totals.updated)}{" "}
          · بایگانی {number(totals.archived)} · بدون تغییر{" "}
          {number(totals.unchanged)}
        </p>
      )}
    </section>
  );
}

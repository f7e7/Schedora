import { useState, type FormEvent } from "react";

type Minutes = {
  record_id: string;
  required_minutes: number;
  placed_minutes: number;
  remaining_minutes: number;
};
type Job = {
  id: string;
  mode: string;
  state: string;
  snapshot_id: string;
  snapshot_digest: string;
  result: null | {
    outcome: string;
    termination_reason: string;
    model_digest: string | null;
    solver_version: string | null;
    validation: {
      valid: boolean;
      complete: boolean;
      validator_version: number;
    } | null;
    partial_plan: null | {
      remaining_minutes: number;
      policy_versions: Record<string, number>;
      placements: {
        occurrence_id: string;
        space_id: string;
        starts_at: string;
        ends_at: string;
      }[];
      unplaced: {
        occurrence_id: string;
        required_minutes: number;
        explanation_fa: string;
        constraint_ids?: string[];
      }[];
      by_component: Minutes[];
      by_course: Minutes[];
    };
  };
};

const uuid = "[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const number = new Intl.NumberFormat("fa-IR");
const utc = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "medium",
  timeStyle: "medium",
  timeZone: "UTC",
});
const outcomes: Record<string, string> = {
  OPTIMAL: "بیشترین پوشش زمانی در مدل این اجرا اثبات شد.",
  FEASIBLE: "یک برنامهٔ معتبر برای جلسات جایگذاری‌شده پیدا شد.",
  TIME_LIMIT: "مهلت حل‌گر پایان یافت.",
  INVALID_INPUT: "ورودی یا شواهد نتیجه نامعتبر است.",
  MISSING_POLICY: "سیاست لازم یافت نشد.",
  PROVEN_INFEASIBLE: "مدل برنامه‌ریزی جزئی ناممکن است.",
  CANCELLED: "اجرا لغو شد.",
  WORKER_FAILURE: "اجرای حل‌گر متوقف شد.",
  INCONCLUSIVE: "اجرا به نتیجهٔ قطعی نرسید.",
};

function MinuteList({ title, rows }: { title: string; rows: Minutes[] }) {
  return (
    <section>
      <h3>{title}</h3>
      <ul>
        {rows.map((row) => (
          <li key={row.record_id}>
            <bdi>{row.record_id}</bdi> · {number.format(row.remaining_minutes)}{" "}
            دقیقه باقی‌مانده از {number.format(row.required_minutes)} دقیقه
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function PartialPlanning() {
  const query = new URLSearchParams(window.location.search);
  const [jobId, setJobId] = useState(query.get("job") ?? "");
  const [job, setJob] = useState<Job>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const action = (event.nativeEvent as SubmitEvent).submitter;
    const load = action instanceof HTMLButtonElement && action.value === "load";
    const data = new FormData(event.currentTarget);
    const [tenant, term] = ["university", "semester"].map((key) =>
      encodeURIComponent(String(data.get(key))),
    );
    const base = `/api/v1/universities/${tenant}/semesters/${term}/scheduling`;
    const snapshot = String(data.get("snapshot"));
    setPending(true);
    setError("");
    setJob(undefined);
    try {
      let response: Response;
      if (load) {
        if (!new RegExp(`^${uuid}$`).test(jobId)) {
          setError("شناسهٔ معتبر اجرا را وارد کنید.");
          return;
        }
        response = await fetch(`${base}/jobs/${encodeURIComponent(jobId)}`, {
          cache: "no-store",
        });
      } else {
        const session = await fetch("/api/v1/auth/session");
        if (!session.ok) {
          setError("از صفحهٔ مدیریت وارد سامانه شوید.");
          return;
        }
        const { csrf_token } = (await session.json()) as { csrf_token: string };
        response = await fetch(`${base}/partial-plans`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf_token,
            "Idempotency-Key": crypto.randomUUID(),
          },
          body: JSON.stringify({ snapshot_id: snapshot }),
        });
      }
      if (!response.ok) {
        setError("درخواست انجام نشد. شناسه‌ها و دسترسی را بررسی کنید.");
        return;
      }
      const result = (await response.json()) as Job;
      if (result.mode !== "partial") {
        setError("این شناسه متعلق به اجرای برنامه‌ریزی جزئی نیست.");
        return;
      }
      setJob(result);
      setJobId(result.id);
    } catch {
      setError("ارتباط با سامانه برقرار نشد.");
    } finally {
      setPending(false);
    }
  }

  const result = job?.result;
  const plan = result?.partial_plan;
  return (
    <main dir="rtl">
      <header>
        <h1>فضای برنامه‌ریزی جزئی</h1>
        <p>
          خروجی این عملیات برای بررسی تعهدات است و وارد تأیید و انتشار نمی‌شود.
        </p>
        <a href="/admin">ورود و مدیریت داده‌ها</a>
      </header>
      <form onSubmit={(event) => void submit(event)}>
        <label>
          شناسهٔ دانشگاه
          <input
            name="university"
            required
            dir="ltr"
            pattern={uuid}
            defaultValue={query.get("university") ?? ""}
          />
        </label>
        <label>
          شناسهٔ نیم‌سال
          <input
            name="semester"
            required
            dir="ltr"
            pattern={uuid}
            defaultValue={query.get("semester") ?? ""}
          />
        </label>
        <label>
          شناسهٔ نسخهٔ ثابت ورودی
          <input
            name="snapshot"
            required
            dir="ltr"
            pattern={uuid}
            defaultValue={query.get("snapshot") ?? ""}
          />
        </label>
        <label>
          شناسهٔ اجرا
          <input
            dir="ltr"
            value={jobId}
            onChange={(event) => setJobId(event.target.value)}
          />
        </label>
        <button disabled={pending}>شروع صریح برنامه‌ریزی جزئی</button>
        <button formNoValidate value="load" disabled={pending}>
          دریافت وضعیت اجرا
        </button>
      </form>
      {pending && <p role="status">در حال دریافت اطلاعات</p>}
      {error && <p role="alert">{error}</p>}
      {job && (
        <section>
          <h2>وضعیت اجرای جزئی</h2>
          <p role="status">
            {result
              ? (outcomes[result.outcome] ?? "اجرا پایان یافت.")
              : "در صف یا در حال اجرا؛ برای مشاهدهٔ نتیجه وضعیت را دوباره دریافت کنید."}
          </p>
          <details className="diagnostic-refs">
            <summary>شواهد اجرا، ورودی و سیاست‌ها</summary>
            <p>
              نسخهٔ ثابت ورودی <bdi>{job.snapshot_id}</bdi> ·{" "}
              <bdi>{job.snapshot_digest}</bdi>
            </p>
            {result && (
              <p>
                مدل <bdi>{result.model_digest ?? "—"}</bdi> · نسخهٔ حل‌گر{" "}
                <bdi>{result.solver_version ?? "—"}</bdi> · نتیجه{" "}
                <bdi>{result.termination_reason}</bdi>
              </p>
            )}
            {result?.validation && (
              <p>
                نسخهٔ اعتبارسنج مستقل{" "}
                {number.format(result.validation.validator_version)} ·{" "}
                {result.validation.valid ? "قیود سخت برقرارند" : "نقض قیود سخت"}
              </p>
            )}
            {plan &&
              Object.entries(plan.policy_versions).map(([id, version]) => (
                <p key={id}>
                  سیاست <bdi>{id}</bdi> · نسخهٔ {number.format(version)}
                </p>
              ))}
          </details>
        </section>
      )}
      {plan && (
        <>
          <section>
            <h2>دقایق تماس باقی‌مانده</h2>
            <p>{number.format(plan.remaining_minutes)} دقیقه</p>
            <MinuteList title="به تفکیک مؤلفه" rows={plan.by_component} />
            <MinuteList title="به تفکیک درس" rows={plan.by_course} />
          </section>
          <section>
            <h2>جلسات جایگذاری‌شده</h2>
            <p>زمان‌ها به وقت هماهنگ جهانی نمایش داده می‌شوند.</p>
            {plan.placements.length === 0 && <p>جلسه‌ای جایگذاری نشده است.</p>}
            <ul>
              {plan.placements.map((row) => (
                <li key={row.occurrence_id}>
                  <bdi>{row.occurrence_id}</bdi> ·{" "}
                  {utc.format(new Date(row.starts_at))} تا{" "}
                  {utc.format(new Date(row.ends_at))} · اتاق{" "}
                  <bdi>{row.space_id}</bdi>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h2>جلسات جایگذاری‌نشده</h2>
            {plan.unplaced.length === 0 && (
              <p>تمام جلسات پوشش داده شدند؛ این اجرا همچنان جزئی است.</p>
            )}
            <ul>
              {plan.unplaced.map((row) => (
                <li key={row.occurrence_id}>
                  <bdi>{row.occurrence_id}</bdi> ·{" "}
                  {number.format(row.required_minutes)} دقیقه ·{" "}
                  {row.explanation_fa}
                  {row.constraint_ids && row.constraint_ids.length > 0 && (
                    <p>
                      شواهد محدودیت <bdi>{row.constraint_ids.join(", ")}</bdi>
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}

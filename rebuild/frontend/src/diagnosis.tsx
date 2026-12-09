import { useState, type FormEvent } from "react";
import { localizedTerm } from "./locale";

const sections = [
  ["proven_conflicting_evidence", "تعارض‌های اثبات‌شده"],
  ["verified_contributing_constraint", "محدودیت‌های مؤثر و تأییدشده"],
  ["inconclusive_hypothesis", "یافته‌های بدون نتیجه قطعی"],
  ["missing_or_inconsistent_input", "داده‌های ناقص یا ناسازگار"],
  ["resource_limited_or_interrupted", "بررسی‌های متوقف‌شده"],
] as const;

const statuses = {
  proven: "ناممکن‌بودن مدل ثبت‌شده دوباره اثبات شد.",
  interrupted: "بررسی تشخیصی به پایان نرسید.",
  input_error: "ورودی یا سیاست لازم ناقص یا ناسازگار است.",
  not_proven: "این اجرا شاهد قابل بررسی برای اثبات ناممکن‌بودن ندارد.",
};

type Report = {
  job_id: string;
  attempt_id: string;
  snapshot_id: string;
  snapshot_digest: string;
  model_digest: string | null;
  policy_versions: Record<string, number>;
  policy_budgets: Record<string, number>;
  solver_version: string | null;
  original_native_status: string | null;
  status: keyof typeof statuses;
  next_investigation_fa: string;
  items: {
    classification: string;
    constraint_id: string;
    source_ids: string[];
    probe_index: number | null;
    explanation_fa: string;
  }[];
  probes: { model_digest: string; native_status: string; omitted: string[] }[];
};

const uuidPattern = "[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";

export default function DiagnosisPage() {
  const [report, setReport] = useState<Report>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const query = new URLSearchParams(window.location.search);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const [tenant, term, job] = ["university", "semester", "job"].map((key) =>
      encodeURIComponent(String(form.get(key))),
    );
    setPending(true);
    setError("");
    setReport(undefined);
    try {
      const session = await fetch("/api/v1/auth/session");
      if (!session.ok) {
        setError("برای مشاهده شواهد، از صفحه مدیریت وارد سامانه شوید.");
        return;
      }
      const { csrf_token } = (await session.json()) as { csrf_token: string };
      const response = await fetch(
        `/api/v1/universities/${tenant}/semesters/${term}/scheduling/jobs/${job}/diagnosis`,
        { method: "POST", headers: { "X-CSRF-Token": csrf_token } },
      );
      if (!response.ok) {
        setError(
          response.status === 409
            ? "اجرای موردنظر هنوز آماده نیست یا پیوند شواهد آن تأیید نشد."
            : "اجرا یافت نشد یا دسترسی لازم را ندارید.",
        );
        return;
      }
      setReport((await response.json()) as Report);
    } catch {
      setError("دریافت گزارش ممکن نشد. دوباره تلاش کنید.");
    } finally {
      setPending(false);
    }
  }

  return (
    <main id="main-content" tabIndex={-1} dir="rtl">
      <header>
        <h1>تشخیص ناممکن‌بودن برنامه</h1>
        <p>
          <a href="/admin">ورود و مدیریت داده‌ها</a>
        </p>
      </header>
      <form onSubmit={(event) => void submit(event)}>
        <label>
          شناسه دانشگاه
          <input
            name="university"
            dir="ltr"
            required
            pattern={uuidPattern}
            defaultValue={query.get("university") ?? ""}
          />
        </label>
        <label>
          شناسه نیم‌سال
          <input
            name="semester"
            dir="ltr"
            required
            pattern={uuidPattern}
            defaultValue={query.get("semester") ?? ""}
          />
        </label>
        <label>
          شناسه اجرای حل‌گر
          <input
            name="job"
            dir="ltr"
            required
            pattern={uuidPattern}
            defaultValue={query.get("job") ?? ""}
          />
        </label>
        <button disabled={pending}>بررسی شواهد</button>
      </form>
      {pending && <p role="status">در حال بررسی مدل ثبت‌شده</p>}
      {error && <p role="alert">{error}</p>}
      {report && (
        <>
          <section aria-labelledby="diagnosis-summary">
            <h2 id="diagnosis-summary">خلاصه</h2>
            <p role="status">{statuses[report.status]}</p>
            <dl className="diagnostic-refs">
              <dt>کار و نوبت اجرای اصلی</dt>
              <dd>
                <bdi>{report.job_id}</bdi> / <bdi>{report.attempt_id}</bdi>
              </dd>
              <dt>نسخه ثابت ورودی و هش</dt>
              <dd>
                <bdi>{report.snapshot_id}</bdi> /{" "}
                <bdi>{report.snapshot_digest}</bdi>
              </dd>
              <dt>هش مدل و وضعیت اصلی حل‌گر</dt>
              <dd>
                <bdi>{report.model_digest ?? "—"}</bdi> /{" "}
                {report.original_native_status
                  ? localizedTerm(report.original_native_status)
                  : "—"}
              </dd>
              <dt>نسخه حل‌گر</dt>
              <dd>
                <bdi>{report.solver_version ?? "—"}</bdi>
              </dd>
              {Object.entries(report.policy_versions).map(([id, version]) => (
                <div key={id}>
                  <dt>نسخه سیاست</dt>
                  <dd>
                    <bdi>{id}</bdi> · {version.toLocaleString("fa-IR")}
                    {report.policy_budgets[id] !== undefined &&
                      ` · سقف درس‌های در تعارض ${report.policy_budgets[id].toLocaleString("fa-IR")}`}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
          {sections.map(([key, title]) => {
            const items = report.items.filter(
              (item) => item.classification === key,
            );
            return (
              items.length > 0 && (
                <section key={key} aria-labelledby={key}>
                  <h2 id={key}>{title}</h2>
                  <ul>
                    {items.map((item) => (
                      <li key={item.constraint_id} className="diagnostic-refs">
                        <p>{item.explanation_fa}</p>
                        <details>
                          <summary>شواهد و رکوردهای منبع</summary>
                          <p>
                            <bdi>{item.constraint_id}</bdi>
                          </p>
                          {item.source_ids.length > 0 && (
                            <ul>
                              {item.source_ids.map((id) => (
                                <li key={id}>
                                  <bdi>{id}</bdi>
                                </li>
                              ))}
                            </ul>
                          )}
                          {item.probe_index !== null && (
                            <p>
                              <bdi>
                                {report.probes[item.probe_index].native_status}
                              </bdi>{" "}
                              ·{" "}
                              <bdi>
                                {report.probes[item.probe_index].model_digest}
                              </bdi>
                            </p>
                          )}
                          {item.probe_index !== null &&
                            report.probes[item.probe_index].omitted.length >
                              0 && (
                              <p>
                                دسته‌های کنارگذاشته‌شده در آزمون{" "}
                                <bdi>
                                  {report.probes[item.probe_index].omitted.join(
                                    ", ",
                                  )}
                                </bdi>
                              </p>
                            )}
                        </details>
                      </li>
                    ))}
                  </ul>
                </section>
              )
            );
          })}
          <section>
            <h2>گام پیشنهادی بررسی</h2>
            <p>{report.next_investigation_fa}</p>
          </section>
        </>
      )}
    </main>
  );
}

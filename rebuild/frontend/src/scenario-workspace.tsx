import { useState, type FormEvent } from "react";
import { zoned, number, LocalizedError, publicError } from "./locale";
import PersianInstant, { readUtcInstant } from "./persian-instant";

type Placement = { occurrence_id: string; space_id: string; starts_at: string };
type Issue = { explanation_fa: string };
type Score = { overall: string | null };
type Comparison = {
  original?: Placement[];
  proposed?: Placement[] | null;
  added_occurrences?: string[];
  removed_occurrences?: string[];
  moved_occurrences?: string[];
  changed_rooms?: { occurrence_id: string; before: string; after: string }[];
  changed_instructors_and_resources?: {
    occurrence_id: string;
    before: unknown;
    after: unknown;
  }[];
  new_before_repair?: Issue[];
  resolved_by_repair?: Issue[];
  new_after_repair?: Issue[];
  base_required_minutes?: number;
  scenario_required_minutes?: number;
  required_minutes_delta?: number;
  base_match_score?: Score | null;
  scenario_match_score?: Score | null;
  match_score_delta?: string;
  validation?: {
    valid: boolean;
    complete: boolean;
    within_negotiable_budget: boolean;
  } | null;
};
type Scenario = {
  id: string;
  scenario_digest: string;
  expires_at: string;
  proposed_changes: { label: string };
  evidence: null | {
    outcome: string;
    reason: string;
    minimum_proven: boolean;
    evaluated_at: string;
    solver_version: string;
    preserved_elapsed: string[];
    comparison: Comparison;
    attempts: {
      scope: string;
      native_status: string;
      model_digest: string | null;
      cost: number | null;
      lower_bound: number | null;
    }[];
  };
};

const uuid = "[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const kinds = {
  none: "بدون تغییر مستقیم",
  roomClosure: "بستن اتاق",
  resourceClosure: "عدم دسترسی منبع مشترک",
  absence: "عدم دسترسی مدرس",
  teacher: "جایگزینی مدرس",
  room: "انتخاب اتاق جایگزین",
  calendar: "انتقال به بازهٔ مصوب جلسه‌ای دیگر",
  section: "خارج‌کردن گروه درسی",
};
type Kind = keyof typeof kinds;
const inputs: Record<Kind, [string, string, string]> = {
  none: ["", "", ""],
  roomClosure: ["شناسهٔ اتاق", "", ""],
  resourceClosure: ["شناسهٔ منبع", "", ""],
  absence: ["شناسهٔ مدرس", "", ""],
  teacher: ["شناسهٔ مؤلفه", "شناسهٔ تخصیص فعلی", "شناسهٔ تخصیص مدرس جایگزین"],
  room: ["شناسهٔ جلسه", "شناسهٔ اتاق جایگزین", ""],
  calendar: ["شناسهٔ جلسه", "شناسهٔ جلسهٔ دارای بازهٔ مصوب", ""],
  section: ["شناسهٔ گروه درسی", "", ""],
};

function closurePeriod(values: FormData) {
  const starts_at = readUtcInstant(values, "starts");
  const ends_at = readUtcInstant(values, "ends");
  if (!starts_at || !ends_at || starts_at >= ends_at)
    throw new LocalizedError("پایان بازه باید بعد از شروع آن باشد.");
  return { starts_at, ends_at };
}

function changes(kind: Kind, values: FormData) {
  const id = String(values.get("entry") ?? "");
  const other = String(values.get("other") ?? "");
  const third = String(values.get("third") ?? "");
  switch (kind) {
    case "roomClosure":
    case "resourceClosure":
      return {
        closures: [
          {
            facility_id: id,
            periods: [{ ...closurePeriod(values), kind: "closed" }],
          },
        ],
      };
    case "absence":
      return {
        availability: [
          {
            instructor_id: id,
            periods: [{ ...closurePeriod(values), kind: "unavailable" }],
          },
        ],
      };
    case "teacher":
      return {
        instructors: [
          {
            component_id: id,
            assignment_id: other,
            replacement_assignment_id: third,
          },
        ],
      };
    case "room":
      return { rooms: [{ occurrence_id: id, space_id: other }] };
    case "calendar":
      return {
        calendar: [{ occurrence_id: id, use_approved_window_from: other }],
      };
    case "section":
      return { exclude_section_ids: [id] };
    case "none":
      return {};
  }
}

async function read<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { code?: string };
    const messages: Record<string, string> = {
      not_found: "سناریو پیدا نشد، منقضی شده یا دسترسی ندارید.",
      scenario_locks_stale:
        "قفل‌های فعال تغییر کرده‌اند. از نسخهٔ ثابت به‌روز استفاده کنید.",
      scenario_elapsed_cutoff_changed:
        "در زمان بررسی، جلسه‌ای شروع شد. ترمیم را دوباره اجرا کنید.",
      scenario_requires_valid_complete_base:
        "نسخهٔ پایه باید معتبر و کامل باشد.",
    };
    throw new LocalizedError(
      messages[body.code ?? ""] ??
        "درخواست انجام نشد. شناسه‌ها و ورودی را بررسی کنید.",
    );
  }
  return (await response.json()) as T;
}

function Agenda({
  label,
  placements,
}: {
  label: string;
  placements?: Placement[] | null;
}) {
  return (
    <details>
      <summary>{label}</summary>
      {!placements && <p>برنامه‌ای برای نمایش در دسترس نیست.</p>}
      <ol>
        {placements?.map((row) => (
          <li key={row.occurrence_id}>
            {zoned(row.starts_at)} · جلسه <bdi>{row.occurrence_id}</bdi> · اتاق{" "}
            <bdi>{row.space_id}</bdi>
          </li>
        ))}
      </ol>
    </details>
  );
}

function ComparisonView({
  evidence,
}: {
  evidence: NonNullable<Scenario["evidence"]>;
}) {
  const report = evidence.comparison;
  const outcomes: Record<string, string> = {
    verified: "ترمیم کامل و مستقل اعتبارسنجی شد.",
    infeasible: "ناممکن‌بودن ترمیم در دامنهٔ بررسی‌شده اثبات شد.",
    inconclusive: "جست‌وجو به نتیجهٔ قطعی نرسید.",
    invalid_input: "ورودی یا شواهد ترمیم ناسازگار بود.",
  };
  return (
    <section>
      <h2>مقایسه و شواهد ترمیم</h2>
      <p role="status">{outcomes[evidence.outcome]}</p>
      {evidence.minimum_proven && (
        <p>کمترین تغییر در دامنهٔ ثبت‌شده اثبات شد.</p>
      )}
      <p>
        جلسات شروع‌شدهٔ حفظ‌شده در زمان بررسی{" "}
        {number(evidence.preserved_elapsed.length)}
      </p>
      {report.base_required_minutes !== undefined && (
        <p>
          دقایق الزامی پایه {number(report.base_required_minutes)} · سناریو{" "}
          {number(report.scenario_required_minutes ?? 0)}
        </p>
      )}
      <p>
        امتیاز تطابق پایه{" "}
        {report.base_match_score?.overall != null
          ? number(Number(report.base_match_score.overall))
          : "ناموجود"}
        {" · "}سناریو{" "}
        {report.scenario_match_score?.overall != null
          ? number(Number(report.scenario_match_score.overall))
          : "ناموجود"}
        {report.match_score_delta !== undefined && (
          <> · تغییر {number(Number(report.match_score_delta))}</>
        )}
      </p>
      <p>زمان نمایش برنامه‌ها به وقت هماهنگ جهانی است.</p>
      <Agenda label="برنامهٔ اصلی" placements={report.original} />
      <Agenda label="برنامهٔ پیشنهادی" placements={report.proposed} />
      {[
        ["جلسات اضافه‌شده", report.added_occurrences],
        ["جلسات حذف‌شده", report.removed_occurrences],
        ["جلسات جابه‌جاشده", report.moved_occurrences],
      ].map(([label, ids]) => (
        <details key={String(label)}>
          <summary>
            {label} · {number(ids?.length ?? 0)}
          </summary>
          <ul>
            {Array.isArray(ids) &&
              ids.map((id) => (
                <li key={id}>
                  <bdi>{id}</bdi>
                </li>
              ))}
          </ul>
        </details>
      ))}
      {report.changed_rooms?.length ? (
        <details>
          <summary>اتاق‌های تغییرکرده</summary>
          <ul>
            {report.changed_rooms.map((row) => (
              <li key={row.occurrence_id}>
                <bdi>{row.occurrence_id}</bdi> · پیشین <bdi>{row.before}</bdi> ·
                جایگزین <bdi>{row.after}</bdi>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {report.changed_instructors_and_resources?.length ? (
        <details>
          <summary>تغییر مدرس و تخصیص منابع</summary>
          {report.changed_instructors_and_resources.map((row) => (
            <div key={row.occurrence_id}>
              <bdi>{row.occurrence_id}</bdi>
              <p>
                پیش از ترمیم <code>{JSON.stringify(row.before)}</code>
              </p>
              <p>
                پس از ترمیم <code>{JSON.stringify(row.after)}</code>
              </p>
            </div>
          ))}
        </details>
      ) : null}
      {(
        [
          ["تعارض‌های ایجادشده پیش از ترمیم", report.new_before_repair],
          ["تعارض‌های رفع‌شده", report.resolved_by_repair],
          ["تعارض‌های جدید پس از ترمیم", report.new_after_repair],
        ] as const
      ).map(
        ([label, issues]) =>
          !!issues?.length && (
            <details key={label}>
              <summary>{label}</summary>
              <ul>
                {issues.map((issue, index) => (
                  <li key={index}>{issue.explanation_fa}</li>
                ))}
              </ul>
            </details>
          ),
      )}
      {report.validation && (
        <p>
          {report.validation.valid &&
          report.validation.complete &&
          report.validation.within_negotiable_budget
            ? "پوشش کامل، قیود سخت و بودجهٔ تعارض تأیید شدند."
            : "اعتبارسنجی کامل موفق نبود."}
        </p>
      )}
      <details>
        <summary>شواهد حل‌گر</summary>
        <p>
          نسخهٔ حل‌گر <bdi>{evidence.solver_version}</bdi> ·{" "}
          <bdi>{evidence.reason}</bdi>
        </p>
        <ol>
          {evidence.attempts.map((row, i) => (
            <li key={i}>
              {row.scope === "affected"
                ? "دامنهٔ اثر اولیه"
                : "دامنهٔ گسترش‌یافته"}{" "}
              · <bdi>{row.native_status}</bdi> ·{" "}
              <bdi>{row.model_digest ?? "—"}</bdi>
              {row.cost !== null && <> · هزینه {number(row.cost)}</>}
              {row.lower_bound !== null && (
                <> · کران پایین {number(row.lower_bound)}</>
              )}
            </li>
          ))}
        </ol>
      </details>
    </section>
  );
}

export default function ScenarioWorkspace() {
  const query = new URLSearchParams(location.search);
  const [kind, setKind] = useState<Kind>("none");
  const [scenario, setScenario] = useState<Scenario>();
  const [context, setContext] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function run(action: () => Promise<void>) {
    setPending(true);
    setError("");
    try {
      await action();
    } catch (problem) {
      setError(publicError(problem));
    } finally {
      setPending(false);
    }
  }

  async function post(url: string, data?: object) {
    const session = await read<{ csrf_token: string }>(
      await fetch("/api/v1/auth/session"),
    );
    return read<Scenario>(
      await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": session.csrf_token,
        },
        body: data ? JSON.stringify(data) : undefined,
      }),
    );
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const button = (event.nativeEvent as SubmitEvent).submitter;
    const load = button instanceof HTMLButtonElement && button.value === "load";
    const form = new FormData(event.currentTarget);
    const [tenant, semester, revision, scenarioId] = [
      "university",
      "semester",
      "revision",
      "scenario",
    ].map((key) => encodeURIComponent(String(form.get(key) ?? "")));
    const base = `/api/v1/universities/${tenant}/semesters/${semester}/scheduling`;
    void run(async () => {
      const prepared = String(form.get("prepared") ?? "");
      const result = load
        ? await read<Scenario>(
            await fetch(`${base}/scenarios/${scenarioId}`, {
              cache: "no-store",
            }),
          )
        : await post(`${base}/revisions/${revision}/scenarios`, {
            label: form.get("label"),
            ...(prepared ? { prepared_snapshot_id: prepared } : {}),
            ...changes(kind, form),
          });
      setContext(base);
      setScenario(result);
    });
  }

  return (
    <main
      id="main-content"
      tabIndex={-1}
      dir="rtl"
      className="academic-workspace diagnostic-refs"
    >
      <header>
        <h1>سناریو و ترمیم برنامه</h1>
        <a href="/admin">ورود و مدیریت داده‌ها</a>
      </header>
      <form onSubmit={submit}>
        <label>
          شناسهٔ دانشگاه
          <input
            required
            dir="ltr"
            name="university"
            pattern={uuid}
            defaultValue={query.get("university") ?? ""}
          />
        </label>
        <label>
          شناسهٔ نیم‌سال
          <input
            required
            dir="ltr"
            name="semester"
            pattern={uuid}
            defaultValue={query.get("semester") ?? ""}
          />
        </label>
        <label>
          شناسهٔ نسخهٔ پایه
          <input
            required
            dir="ltr"
            name="revision"
            pattern={uuid}
            defaultValue={query.get("revision") ?? ""}
          />
        </label>
        <label>
          نام سناریو
          <input required name="label" maxLength={120} />
        </label>
        <label>
          شناسهٔ ورودی ثابت آماده، شامل تغییرات مصوب
          <input dir="ltr" name="prepared" pattern={uuid} />
        </label>
        <label>
          تغییر مستقیم
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as Kind)}
          >
            {Object.entries(kinds).map(([key, title]) => (
              <option key={key} value={key}>
                {title}
              </option>
            ))}
          </select>
        </label>
        {inputs[kind].map(
          (label, index) =>
            label && (
              <label key={label}>
                {label}
                <input
                  required
                  dir="ltr"
                  name={["entry", "other", "third"][index]}
                  pattern={uuid}
                />
              </label>
            ),
        )}
        {["roomClosure", "resourceClosure", "absence"].includes(kind) && (
          <>
            <PersianInstant name="starts" legend="شروع بازه" required />
            <PersianInstant name="ends" legend="پایان بازه" required />
          </>
        )}
        <button disabled={pending}>ایجاد سناریو</button>
        <label>
          شناسهٔ سناریوی ذخیره‌شده
          <input
            dir="ltr"
            name="scenario"
            pattern={uuid}
            defaultValue={query.get("scenario") ?? ""}
          />
        </label>
        <button disabled={pending} value="load" formNoValidate>
          بازکردن سناریو
        </button>
      </form>
      {pending && <p role="status">در حال بررسی</p>}
      {error && <p role="alert">{error}</p>}
      {scenario && (
        <section>
          <h2>{scenario.proposed_changes.label}</h2>
          <p>
            شناسهٔ سناریو <bdi>{scenario.id}</bdi>
          </p>
          <p>پایان نگهداری به وقت هماهنگ جهانی {zoned(scenario.expires_at)}</p>
          {!scenario.evidence && (
            <button
              disabled={pending}
              onClick={() =>
                void run(async () => {
                  setScenario(
                    await post(`${context}/scenarios/${scenario.id}/repair`),
                  );
                })
              }
            >
              اجرای ترمیم
            </button>
          )}
        </section>
      )}
      {scenario?.evidence && <ComparisonView evidence={scenario.evidence} />}
    </main>
  );
}

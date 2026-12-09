import { useState } from "react";
import {
  academicDate,
  localizedTerm,
  zoned,
  number,
  LocalizedError,
  publicError,
  utcOffset,
} from "./locale";

type Value =
  string | number | boolean | null | Value[] | { [key: string]: Value };
type Row = { [key: string]: Value };
type Report = { revision_id: string; rows: Row[]; summary: Row };
type Version = { revision_id: string; active: boolean; published_at: string };
type Notice = { id: string; message_fa: string };

const kinds = {
  student: "برنامهٔ دانشجویی من",
  instructor: "برنامه و بار تدریس من",
  group: "برنامهٔ گروه دانشجویی",
  course: "برنامهٔ درس",
  section: "برنامهٔ کلاس درس",
  department: "برنامهٔ گروه آموزشی",
  faculty: "برنامهٔ دانشکده",
  program: "برنامهٔ رشته",
  room: "استفاده از اتاق‌ها",
  resource: "استفاده از منابع",
  workload: "بار تدریس",
  coverage: "پوشش درس‌ها و گروه‌ها",
  quality: "کیفیت برنامه و امتیاز تطابق",
  history: "سابقهٔ انتشار و اصلاحیه‌ها",
  evidence: "شواهد حل‌گر و اعتبارسنجی",
};
type Kind = keyof typeof kinds;
const targets: Kind[] = [
  "group",
  "course",
  "section",
  "department",
  "faculty",
  "program",
  "room",
  "resource",
];
const labels: Record<string, string> = {
  occurrence_id: "شناسهٔ جلسه",
  course_id: "شناسهٔ درس",
  course: "درس",
  section_id: "شناسهٔ کلاس درس",
  section: "کلاس درس",
  space_id: "شناسهٔ اتاق",
  room: "اتاق",
  component_kind: "نوع جلسه",
  starts_at: "شروع",
  ends_at: "پایان",
  academic_date: "تاریخ آموزشی",
  campus_timezone: "منطقهٔ زمانی پردیس",
  minutes: "دقیقه",
  visible_meetings: "تعداد جلسات قابل مشاهده",
  visible_contact_minutes: "دقیقه‌های آموزشی قابل مشاهده",
  workload: "بار تدریس",
  instructor_id: "شناسهٔ مدرس",
  contact_minutes: "دقیقهٔ تدریس",
  allocated_credits: "اعتبار تخصیص‌یافته",
  academic_groups: "گروه‌های دانشجویی",
  academic_programs: "رشته‌ها",
  facility_id: "شناسهٔ فضا یا منبع",
  facility: "فضا یا منبع",
  units: "واحد",
  capacity: "ظرفیت",
  allocated_unit_minutes: "واحد-دقیقهٔ تخصیص‌یافته",
  utilization: "میزان استفاده",
  dimension: "بعد گزارش",
  required_minutes: "دقیقهٔ الزامی",
  placed_minutes: "دقیقهٔ برنامه‌ریزی‌شده",
  publication_id: "شناسهٔ انتشار",
  published_at: "زمان انتشار",
  revision_id: "شناسهٔ نسخه",
  reason: "دلیل",
  affected_occurrences: "جلسات متأثر",
  hard_valid: "اعتبار قیود قطعی",
  complete: "کامل",
  within_negotiable_budget: "در محدودهٔ تعارض مجاز",
  visible_hard_violations: "نقض قطعی قابل مشاهده",
  visible_negotiable_conflicts: "تعارض قابل مذاکرهٔ قابل مشاهده",
  match_score: "امتیاز تطابق",
  score_status: "وضعیت امتیاز",
  validator_version: "نسخهٔ اعتبارسنج",
  snapshot_digest: "اثر انگشت ورودی",
  source_job_id: "شناسهٔ اجرای مبدأ",
  source_job_outcome: "نتیجهٔ اجرای مبدأ",
  source_solver_version: "نسخهٔ حل‌گر مبدأ",
  id: "شناسه",
  name: "نام",
  overall: "امتیاز کل",
  metrics: "شاخص‌ها",
  code: "کد",
  occurrences: "جلسات",
};
const messages: Record<string, string> = {
  not_found: "گزارش یافت نشد یا دسترسی لازم را ندارید.",
  report_calendar_kind: "این گزارش خروجی تقویم ندارد.",
  report_target_not_permitted: "این گزارش شناسهٔ هدف نمی‌پذیرد.",
  report_export_too_large: "حجم گزارش برای دریافت فایل بیش از حد مجاز است.",
  report_pdf_font_unavailable: "قلم لازم برای خروجی PDF در سرور در دسترس نیست.",
};

function show(key: string, value: Value, zone = "UTC"): React.ReactNode {
  if (value === null) return "ناموجود";
  if (typeof value === "number") return number(value);
  if (typeof value === "boolean") return value ? "بله" : "خیر";
  if (Array.isArray(value))
    return value.length ? (
      <ul>
        {value.map((item, index) => (
          <li key={index}>{show(key, item, zone)}</li>
        ))}
      </ul>
    ) : (
      "خالی"
    );
  if (typeof value === "object")
    return (
      <dl>
        {Object.entries(value).map(([field, item]) => (
          <div key={field}>
            <dt>{labels[field] ?? "جزئیات"}</dt>
            <dd>{show(field, item, zone)}</dd>
          </div>
        ))}
      </dl>
    );
  if (["starts_at", "ends_at", "published_at"].includes(key))
    return (
      <>
        <time dateTime={value}>{zoned(value, zone)}</time>{" "}
        <bdi>{utcOffset(value, zone)}</bdi>
      </>
    );
  if (key === "academic_date")
    return <time dateTime={value}>{academicDate(value)}</time>;
  if (
    [
      "component_kind",
      "dimension",
      "score_status",
      "source_job_outcome",
      "native_status",
    ].includes(key)
  )
    return localizedTerm(value);
  if (
    ["overall", "normalized", "allocated_credits"].includes(key) &&
    Number.isFinite(Number(value))
  )
    return number(Number(value));
  if (key === "code")
    return (
      <details>
        <summary>کد تشخیصی</summary>
        <bdi>{value}</bdi>
      </details>
    );
  return <bdi>{value}</bdi>;
}

async function ensure(response: Response) {
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { code?: string };
    throw new LocalizedError(messages[body.code ?? ""] ?? "درخواست انجام نشد.");
  }
  return response;
}

export default function ReportWorkspace() {
  const query = new URLSearchParams(location.search);
  const [university, setUniversity] = useState(query.get("university") ?? "");
  const [semester, setSemester] = useState(query.get("semester") ?? "");
  const dashboardRole = query.get("role");
  const [kind, setKind] = useState<Kind>(
    dashboardRole === "professor"
      ? "instructor"
      : dashboardRole === "faculty_manager"
        ? "faculty"
        : dashboardRole === "department_manager"
          ? "department"
          : "student",
  );
  const [target, setTarget] = useState("");
  const [versions, setVersions] = useState<Version[]>();
  const [revision, setRevision] = useState("");
  const [report, setReport] = useState<Report>();
  const [notices, setNotices] = useState<Notice[]>();
  const [format, setFormat] = useState("xlsx");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const scope = `/api/v1/universities/${encodeURIComponent(university)}/semesters/${encodeURIComponent(semester)}/scheduling`;
  const base = `${scope}/reports`;
  const personal = kind === "student" || kind === "instructor";
  const timetable = personal || targets.includes(kind);
  const scoped = Boolean(university && semester);
  const keys = new Set(report?.rows.flatMap(Object.keys) ?? []);
  const primary = [
    "course",
    "academic_date",
    "starts_at",
    "ends_at",
    "room",
    "section",
  ];
  const columns = [...primary.filter((key) => keys.delete(key)), ...keys];

  function reset() {
    setVersions(undefined);
    setReport(undefined);
    setNotices(undefined);
    setRevision("");
    setTarget("");
  }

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

  async function loadVersions() {
    const response = await ensure(await fetch(`${base}/versions?kind=${kind}`));
    const list = (await response.json()) as Version[];
    setVersions(list);
    setRevision(list[0]?.revision_id ?? "");
    setReport(undefined);
  }

  async function loadReport() {
    const options = new URLSearchParams({ kind, revision_id: revision });
    if (target) options.set("target_id", target);
    const response = await ensure(await fetch(`${base}?${options}`));
    setReport((await response.json()) as Report);
  }

  async function download() {
    const session = await ensure(await fetch("/api/v1/auth/session"));
    const { csrf_token } = (await session.json()) as { csrf_token: string };
    const response = await ensure(
      await fetch(`${base}/exports`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf_token,
        },
        body: JSON.stringify({
          kind,
          format,
          revision_id: revision,
          target_id: target || null,
        }),
      }),
    );
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `schedora-${kind}-${revision}.${format}`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <main
      id="main-content"
      tabIndex={-1}
      dir="rtl"
      className="academic-workspace diagnostic-refs report-workspace"
    >
      <header>
        <h1>برنامهٔ درسی و گزارش‌ها</h1>
        <a href="/">خانه</a>
      </header>
      <fieldset disabled={pending}>
        <legend>گزارش و نسخه</legend>
        <label>
          شناسهٔ دانشگاه
          <input
            dir="ltr"
            value={university}
            onChange={(event) => {
              setUniversity(event.target.value);
              reset();
            }}
          />
        </label>
        <label>
          شناسهٔ نیم‌سال
          <input
            dir="ltr"
            value={semester}
            onChange={(event) => {
              setSemester(event.target.value);
              reset();
            }}
          />
        </label>
        <label htmlFor="report-kind">نوع گزارش</label>
        <select
          id="report-kind"
          value={kind}
          onChange={(event) => {
            setKind(event.target.value as Kind);
            setFormat("xlsx");
            reset();
          }}
        >
          {Object.entries(kinds).map(([key, title]) => (
            <option key={key} value={key}>
              {title}
            </option>
          ))}
        </select>
        <button disabled={!scoped} onClick={() => void run(loadVersions)}>
          دریافت نسخه‌ها
        </button>
        {versions?.length === 0 && (
          <p>هیچ نسخه‌ای در محدودهٔ دسترسی شما وجود ندارد.</p>
        )}
        {Boolean(versions?.length) && (
          <>
            <label htmlFor="report-version">نسخهٔ انتشار</label>
            <select
              id="report-version"
              value={revision}
              onChange={(event) => {
                setRevision(event.target.value);
                setReport(undefined);
              }}
            >
              {versions?.map((row) => (
                <option key={row.revision_id} value={row.revision_id}>
                  {row.active ? "انتشار فعال" : "انتشار پیشین"} ·{" "}
                  {zoned(row.published_at)} · {row.revision_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </>
        )}
        {targets.includes(kind) && (
          <label>
            شناسهٔ هدف (اختیاری)
            <input
              dir="ltr"
              value={target}
              onChange={(event) => {
                setTarget(event.target.value);
                setReport(undefined);
              }}
            />
          </label>
        )}
        <button disabled={!revision} onClick={() => void run(loadReport)}>
          نمایش گزارش
        </button>
      </fieldset>
      {pending && <p role="status">در حال دریافت داده‌ها</p>}
      {error && <p role="alert">{error}</p>}
      {report && (
        <section>
          <h2>{kinds[kind]}</h2>
          <p role="status">گزارش نسخهٔ انتخاب‌شده آماده است.</p>
          <p>
            نسخهٔ گزارش <bdi>{report.revision_id}</bdi>
          </p>
          {show("summary", report.summary)}
          {report.rows.length ? (
            <div
              className="table-region"
              tabIndex={0}
              role="region"
              aria-label="جدول گزارش"
            >
              <table>
                <thead>
                  <tr>
                    {columns.map((key) => (
                      <th scope="col" key={key}>
                        {labels[key] ?? "جزئیات"}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {report.rows.map((row, index) => (
                    <tr key={index}>
                      {columns.map((key) => (
                        <td key={key}>
                          {show(
                            key,
                            row[key] ?? null,
                            String(row.campus_timezone ?? "UTC"),
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>ردیفی برای نمایش وجود ندارد.</p>
          )}
          <label htmlFor="report-format">قالب خروجی</label>
          <select
            id="report-format"
            value={format}
            onChange={(event) => setFormat(event.target.value)}
          >
            {["xlsx", "pdf", "csv", "json", ...(timetable ? ["ics"] : [])].map(
              (item) => (
                <option key={item} value={item}>
                  {item.toUpperCase()}
                </option>
              ),
            )}
          </select>
          <button disabled={pending} onClick={() => void run(download)}>
            دریافت فایل
          </button>
        </section>
      )}
      {personal && (
        <section>
          <h2>به‌روزرسانی‌های برنامهٔ من</h2>
          <button
            disabled={!scoped || pending}
            onClick={() =>
              void run(async () => {
                const response = await ensure(
                  await fetch(`${scope}/publications/notifications`),
                );
                setNotices((await response.json()) as Notice[]);
              })
            }
          >
            دریافت اعلان‌ها
          </button>
          {notices &&
            (notices.length ? (
              <ul>
                {notices.map((notice) => (
                  <li key={notice.id}>{notice.message_fa}</li>
                ))}
              </ul>
            ) : (
              <p>اعلانی وجود ندارد.</p>
            ))}
        </section>
      )}
    </main>
  );
}

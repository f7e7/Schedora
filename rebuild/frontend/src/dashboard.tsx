import { useEffect, useState, type FormEvent } from "react";
import { academicDate, number, publicError, zoned } from "./locale";
import PersianInstant, { readUtcInstant } from "./persian-instant";

type Value = string | number | boolean | null;
type Row = Record<string, Value>;
type University = { university_id: string; name: string; roles: string[] };
type Index = {
  universities: University[];
  platform: { universities: Row[] } | null;
};
type Window = { kind: string; starts_at: string; ends_at: string };
type AvailabilityData = { digest: string; windows: Window[] };
type View = {
  status: string;
  generated_at: string;
  source_updated_at?: string;
  round_id?: string;
  terms: Row[];
  faculties: Row[];
  departments: Row[];
  metrics: Row;
  sections: Record<string, unknown> & { availability?: AvailabilityData };
  links: string[];
};

const roles: Record<string, string> = {
  platform_admin: "مدیر سامانه",
  university_admin: "مدیر دانشگاه",
  education_manager: "مدیر آموزش",
  faculty_manager: "مدیر دانشکده",
  department_manager: "مدیر گروه آموزشی",
  scheduling_operator: "کارشناس زمان‌بندی",
  professor: "استاد",
  student: "دانشجو",
  auditor: "بازرس",
  president: "رئیس دانشگاه",
  publisher: "مسئول انتشار",
};
const labels: Record<string, string> = {
  offerings: "درس‌های ارائه‌شده",
  components: "اجزای آموزشی",
  assignments: "تخصیص استاد",
  generated_occurrences: "جلسه‌های تقویم",
  calendars: "پردیس‌های دارای تقویم",
  unassigned_components: "اجزای بدون استاد",
  pending_invitations: "دعوت‌های در انتظار",
  authorized_users: "کاربران فعال دانشگاه",
  grants: "مجوزهای قابل مدیریت",
  allocated_credits: "واحد موظفی",
  programs: "رشته‌های تحصیلی",
  merge_candidates: "پیشنهادهای ادغام",
  selections: "انتخاب‌های گروه",
  effective_policies: "سیاست‌های مؤثر",
  outstanding_approvals: "سیاست‌های در انتظار بررسی",
  published_meetings: "جلسه‌های منتشرشده",
  published_minutes: "دقایق آموزشی منتشرشده",
  availability_windows: "بازه‌های دسترسی",
  notifications: "اعلان‌های برنامه",
  snapshots: "نسخه‌های ورودی",
  jobs: "اجراهای زمان‌بندی",
  revisions: "نسخه‌های برنامه",
  alternatives: "گزینه‌های زمان‌بندی",
  proposals: "پیشنهادهای بررسی",
  assembly_rounds: "دوره‌های انتخاب",
  assembled_composites: "برنامه‌های ترکیبی",
  publications: "انتشارها",
  amendments: "اصلاحیه‌ها",
  notifications_pending: "اعلان‌های در صف",
  notifications_delivered: "اعلان‌های تحویل‌شده",
  notifications_failed: "اعلان‌های ناموفق",
  notifications_excluded: "اعلان‌های کنارگذاشته‌شده",
  department_readiness: "آمادگی گروه‌های آموزشی",
  department_selections: "آخرین انتخاب هر گروه",
  policies: "وضعیت سیاست‌های دانشگاه",
  timetable: "برنامهٔ منتشرشده",
  workload: "موظفی آموزشی",
  audit: "رویدادهای حسابرسی",
  selection_pins: "انتخاب‌های ثبت‌شده در پیشنهاد",
  name: "نام",
  code: "کد",
  id: "شناسه",
  role: "نقش",
  state: "وضعیت اجرا",
  outcome: "نتیجه",
  status: "وضعیت",
  onboarded: "مدیر دانشگاه فعال",
  starts_on: "شروع",
  ends_before: "پایان اعتبار",
  starts_at: "زمان شروع",
  ends_at: "زمان پایان",
  course: "درس",
  room: "فضا",
  section: "گروه درس",
  minutes: "دقیقه",
  contact_minutes: "دقایق تدریس",
  desired_count: "تعداد هدف",
  actual_count: "تعداد ثبت‌شده",
  version: "نسخه",
  source_id: "بخش مبدأ",
  target_id: "بخش مقصد",
  category: "دسته",
  effective: "در حال اجرا",
  created_at: "زمان ثبت",
  delivered_at: "زمان اعلان",
  decided_at: "زمان تصمیم",
  complete: "پوشش کامل",
  hard_valid: "اعتبار قیود قطعی",
  in_budget: "تعارض در سقف مجاز",
  placed: "جلسه‌های جانمایی‌شده",
  hard_conflicts: "تعارض قطعی",
  negotiable_conflicts: "تعارض قابل مذاکره",
  action: "رویداد",
  active: "انتشار جاری",
  revision_id: "شناسهٔ نسخهٔ برنامه",
  snapshot_id: "شناسهٔ نسخهٔ ورودی",
  submission_id: "شناسهٔ پیشنهاد",
  publication_id: "شناسهٔ انتشار",
  round_id: "شناسهٔ دورهٔ انتخاب",
  department_id: "شناسهٔ گروه آموزشی",
  alternative_id: "شناسهٔ گزینه",
  solver_version: "نسخهٔ حل‌گر",
  publication_readiness: "آمادگی انتشار",
  rank: "رتبه",
  campuses: "پردیس‌ها",
  courses: "درس‌های فهرست آموزشی",
  validation_findings: "یافته‌های اعتبارسنجی",
  explanation_fa: "شرح",
  reason: "دلیل",
  affected: "جلسه‌های تحت تأثیر",
  message_fa: "پیام",
  invitations: "دعوت‌ها",
  expires_at: "پایان اعتبار",
};
const states: Record<string, string> = {
  select_term: "نیم‌سال را انتخاب کنید.",
  ready: "داده‌های نیم‌سال بارگیری شد.",
  no_records: "هیچ نیم‌سالی ثبت نشده است.",
  no_published_schedule: "برای این نیم‌سال برنامه‌ای منتشر نشده است.",
  missing_configuration: "ورودی‌های آموزشی یا تقویم نیم‌سال کامل نیست.",
  incomplete_scheduling: "آماده‌سازی یا زمان‌بندی نیم‌سال کامل نیست.",
  queued: "در صف",
  running: "در حال اجرا",
  finished: "پایان‌یافته",
  FEASIBLE: "شدنی",
  OPTIMAL: "بهینه",
  PROVEN_INFEASIBLE: "ناممکن با اثبات",
  TIME_LIMIT: "پایان مهلت حل",
  INCONCLUSIVE: "نتیجهٔ نامشخص",
  CANCELLED: "لغوشده",
  WORKER_FAILURE: "خطای اجرا",
  MISSING_POLICY: "سیاست تعیین نشده",
  INVALID_INPUT: "ورودی نامعتبر",
  approve: "تأییدشده",
  reject: "ردشده",
  request_revision: "درخواست بازبینی",
  submitted: "در انتظار بررسی",
  approved: "تأییدشده",
  rejected: "ردشده",
  draft: "پیش‌نویس",
  active: "فعال",
  superseded: "جایگزین‌شده",
  expired: "منقضی",
  eligible: "آمادهٔ انتشار",
  no_approval: "نسخهٔ تأییدشده‌ای وجود ندارد",
  publication_already_active: "این نسخه اکنون منتشر شده است",
  publication_policy_missing: "سیاست انتشار تعیین نشده است",
  publication_policy_blocks: "سیاست دانشگاه مانع انتشار است",
  publication_approval_stale: "تأیید قبلی معتبر نیست",
  publication_validation_failed: "اعتبارسنجی انتشار ناموفق است",
  publication_amendment_required: "ثبت اصلاحیه لازم است",
  publication_amendment_stale: "اصلاحیه نیازمند بازبینی است",
  publication_policy_blocks_amendment: "سیاست دانشگاه مانع اصلاحیه است",
  publication_policy_conflict: "سیاست‌های انتشار متعارض‌اند",
  publication_policy_invalid: "سیاست انتشار نامعتبر است",
  hard: "تعارض قطعی",
  negotiable: "تعارض قابل مذاکره",
  omission: "جلسهٔ بدون جانمایی",
  workload: "موظفی آموزشی",
  constraints: "قیود زمان‌بندی",
  negotiable_conflicts: "تعارض‌های قابل مذاکره",
  course_merge: "ادغام درس",
  resource_intervals: "بازه‌های منابع",
  publication: "انتشار",
  academic_constraints: "قیود آموزشی",
  university_created: "ثبت دانشگاه",
  invitation_created: "ثبت دعوت",
  grant_accepted: "پذیرش مجوز",
  grant_revoked: "لغو مجوز",
  closed: "بسته‌شده",
  pending: "در انتظار",
};

class DashboardError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/v1" + path, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    const status = response.status;
    const message =
      status === 401
        ? "نشست پایان یافته است. دوباره وارد شوید."
        : problem.code === "dashboard_invalid_term"
          ? "نیم‌سال انتخاب‌شده معتبر نیست."
          : problem.code === "dashboard_grant_expired"
            ? "اعتبار مجوز این نقش پایان یافته است."
            : status === 403 || status === 404
              ? "به این نما یا داده‌ها دسترسی ندارید."
              : publicError(problem.code);
    throw new DashboardError(message, status);
  }
  if (response.status === 202 || response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function message(error: unknown) {
  return error instanceof DashboardError
    ? error.message
    : "درخواست داشبورد انجام نشد.";
}

async function write(
  path: string,
  data: object,
  method = "POST",
  authenticated = true,
) {
  const csrf = authenticated
    ? (await request<{ csrf_token: string }>("/auth/session")).csrf_token
    : "";
  return request(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify(data),
  });
}

function display(field: string, value: Value, row: Row) {
  if (value === null || value === undefined) return "ثبت نشده";
  if (typeof value === "boolean") return value ? "بله" : "خیر";
  if (typeof value === "number") return number(value);
  if (field === "allocated_credits") return number(Number(value));
  if (field.endsWith("_at"))
    return zoned(value, String(row.campus_timezone ?? "UTC"));
  if (field.endsWith("_on") || field === "ends_before")
    return academicDate(value);
  return states[value] ?? roles[value] ?? value;
}

function Grid({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <section className="dashboard-block">
      <h2>{labels[title] ?? title}</h2>
      {rows.length === 0 ? (
        <p>رکوردی ثبت نشده است.</p>
      ) : (
        <ul className="dashboard-grid">
          {rows.map((row, i) => (
            <li key={String(row.id ?? row.submission_id ?? i)}>
              <dl className="dashboard-fields">
                {Object.entries(row)
                  .filter(([field]) => field in labels)
                  .map(([field, value]) => (
                    <div key={field}>
                      <dt>{labels[field]}</dt>
                      <dd>
                        <bdi>{display(field, value, row)}</bdi>
                      </dd>
                    </div>
                  ))}
              </dl>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Availability({
  path,
  data,
  refresh,
}: {
  path: string;
  data: AvailabilityData;
  refresh: () => void;
}) {
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(windows: Window[]) {
    setBusy(true);
    setFeedback("");
    try {
      await write(path, { expected_digest: data.digest, windows }, "PUT");
      refresh();
    } catch (error) {
      setFeedback(message(error));
    } finally {
      setBusy(false);
    }
  }
  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const start = readUtcInstant(form, "start");
      const end = readUtcInstant(form, "end");
      if (!start || !end || start >= end) {
        setFeedback("پایان بازه باید پس از شروع باشد.");
        return;
      }
      void save([
        ...data.windows,
        { kind: String(form.get("kind")), starts_at: start, ends_at: end },
      ]);
    } catch (problem) {
      setFeedback(publicError(problem));
    }
  }
  return (
    <section className="dashboard-block">
      <h2>دسترسی برای تدریس</h2>
      <ul className="dashboard-grid">
        {data.windows.map((item, index) => (
          <li key={item.kind + item.starts_at + item.ends_at}>
            <p>
              {item.kind === "preferred" ? "زمان ترجیحی" : "زمان عدم دسترسی"}{" "}
              {zoned(item.starts_at)} تا {zoned(item.ends_at)}
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void save(data.windows.filter((_, i) => i !== index))
              }
            >
              حذف بازه
            </button>
          </li>
        ))}
      </ul>
      <form className="dashboard-filters" onSubmit={add}>
        <label>
          نوع بازه
          <select name="kind">
            <option value="preferred">ترجیحی</option>
            <option value="unavailable">عدم دسترسی</option>
          </select>
        </label>
        <PersianInstant name="start" legend="شروع" required />
        <PersianInstant name="end" legend="پایان" required />
        <button disabled={busy}>افزودن بازه</button>
      </form>
      {feedback && <p role="alert">{feedback}</p>}
    </section>
  );
}

function WorkflowLinks({
  view,
  base,
}: {
  view: View;
  base: Record<string, string>;
}) {
  const first = (name: string) =>
    (view.sections[name] as Row[] | undefined)?.[0];
  const workflow: Record<string, [string, string, Record<string, string>?]> = {
    admin: ["/admin", "مدیریت داده‌های دانشگاه"],
    reports: ["/scheduling/reports", "برنامه و خروجی‌ها"],
    president: [
      "/scheduling/governance",
      "بررسی و تصمیم رئیس دانشگاه",
      { mode: "president" },
    ],
    publication: ["/scheduling/publication", "آمادگی انتشار و اصلاحیه‌ها"],
    global: [
      "/scheduling/governance",
      "ترکیب برنامهٔ دانشگاه",
      { mode: "global" },
    ],
    department: [
      "/scheduling/governance",
      "مقایسهٔ گزینه‌ها و انتخاب گروه",
      {
        mode: "department",
        department: base.department || String(view.departments[0]?.id ?? ""),
        round: String(
          view.round_id ?? first("department_selections")?.round_id ?? "",
        ),
      },
    ],
    editor: [
      "/scheduling/editor",
      "بازبینی و ویرایش برنامه",
      { revision: String(first("revisions")?.id ?? "") },
    ],
    diagnosis: [
      "/scheduling/diagnosis",
      "بررسی شواهد و تشخیص زمان‌بندی",
      { job: String(first("jobs")?.id ?? "") },
    ],
  };
  if (!view.links.length) return null;
  return (
    <nav aria-label="فرایندهای این نما">
      <ul className="navigation">
        {view.links
          .filter((key) => key in workflow)
          .map((key) => {
            const [path, title, extra] = workflow[key];
            return (
              <li key={key}>
                <a
                  href={path + "?" + new URLSearchParams({ ...base, ...extra })}
                >
                  {title}
                </a>
              </li>
            );
          })}
      </ul>
    </nav>
  );
}

export default function Dashboard() {
  const query = new URLSearchParams(window.location.search);
  const [university, setUniversity] = useState(query.get("university") ?? "");
  const [role, setRole] = useState(query.get("role") ?? "");
  const [term, setTerm] = useState(query.get("semester") ?? "");
  const [faculty, setFaculty] = useState(query.get("faculty") ?? "");
  const [department, setDepartment] = useState(query.get("department") ?? "");
  const [index, setIndex] = useState<Index>();
  const [view, setView] = useState<View>();
  const [viewKey, setViewKey] = useState("");
  const [controlsKey, setControlsKey] = useState("");
  const [error, setError] = useState("");
  const [login, setLogin] = useState(false);
  const [pending, setPending] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const rolesHere =
    index?.universities.find((item) => item.university_id === university)
      ?.roles ?? [];
  const refresh = () => setAttempt((value) => value + 1);
  const controls = university + "/" + role;
  const selection = [controls, term, faculty, department, attempt].join("/");
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams();
    if (term) params.set("semester_id", term);
    if (faculty) params.set("faculty_id", faculty);
    if (department) params.set("department_id", department);
    const options = { signal: controller.signal };
    void (async () => {
      await Promise.resolve();
      if (controller.signal.aborted) return;
      setError("");
      setPending(true);
      try {
        const available = await request<Index>("/dashboards", options);
        if (controller.signal.aborted) return;
        setIndex(available);
        setLogin(false);
        if (role === "platform_admin" && !available.platform)
          throw new DashboardError("به مدیریت سامانه دسترسی ندارید.", 403);
        if (role && role !== "platform_admin" && university) {
          const current = await request<View>(
            "/universities/" +
              encodeURIComponent(university) +
              "/dashboards/" +
              encodeURIComponent(role) +
              "?" +
              params,
            options,
          );
          if (!controller.signal.aborted) {
            setView(current);
            setViewKey(selection);
            setControlsKey(controls);
          }
        }
      } catch (problem) {
        if (!controller.signal.aborted) {
          setError(message(problem));
          setView(undefined);
          if (problem instanceof DashboardError && problem.status === 401) {
            setIndex(undefined);
            setLogin(true);
          }
        }
      } finally {
        if (!controller.signal.aborted) setPending(false);
      }
    })();
    return () => controller.abort();
  }, [university, role, term, faculty, department, selection, controls]);
  function reset() {
    setTerm("");
    setFaculty("");
    setDepartment("");
  }
  async function submit(event: FormEvent<HTMLFormElement>, platform = false) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const fields = Object.fromEntries(
        [...form].filter(([, value]) => value !== ""),
      );
      await write(
        platform ? "/platform/universities" : "/auth/login",
        fields,
        "POST",
        platform,
      );
      refresh();
    } catch (problem) {
      setError(message(problem));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main id="main-content" tabIndex={-1} className="dashboard">
      <header>
        <a href="/">خانهٔ سامانه</a>
        <h1>داشبورد نقش‌ها</h1>
        {role in roles && <h2>{roles[role]}</h2>}
      </header>
      {error && <p role="alert">{error}</p>}
      {pending && <p role="status">در حال بارگیری داشبورد</p>}
      {!pending && !index && !login && (
        <button type="button" onClick={refresh}>
          تلاش دوباره
        </button>
      )}
      {!pending && login && (
        <form
          className="dashboard-filters"
          onSubmit={(event) => void submit(event)}
        >
          <label>
            ایمیل
            <input
              name="email"
              type="email"
              required
              autoComplete="username"
              dir="ltr"
            />
          </label>
          <label>
            گذرواژه
            <input
              name="password"
              type="password"
              required
              autoComplete="current-password"
            />
          </label>
          <label>
            رمز یک‌بارمصرف
            <input
              name="otp"
              inputMode="numeric"
              autoComplete="one-time-code"
              dir="ltr"
            />
          </label>
          <button disabled={busy}>ورود</button>
        </form>
      )}
      {index && (
        <>
          <div className="dashboard-filters">
            <label>
              دانشگاه
              <select
                value={university}
                onChange={(event) => {
                  setUniversity(event.target.value);
                  setRole("");
                  reset();
                }}
              >
                <option value="">انتخاب دانشگاه</option>
                {index.universities.map((item) => (
                  <option key={item.university_id} value={item.university_id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              نقش
              <select
                value={role}
                onChange={(event) => {
                  setRole(event.target.value);
                  reset();
                }}
              >
                <option value="">انتخاب نقش</option>
                {index.platform && (
                  <option value="platform_admin">{roles.platform_admin}</option>
                )}
                {rolesHere.map((item) => (
                  <option key={item} value={item}>
                    {roles[item]}
                  </option>
                ))}
              </select>
            </label>
            {view && controlsKey === controls && (
              <>
                <label>
                  نیم‌سال
                  <select
                    value={term}
                    onChange={(event) => setTerm(event.target.value)}
                  >
                    <option value="">انتخاب نیم‌سال</option>
                    {view.terms.map((item) => (
                      <option key={String(item.id)} value={String(item.id)}>
                        {item.code} · {academicDate(String(item.starts_on))}
                      </option>
                    ))}
                  </select>
                </label>
                {view.faculties.length > 0 && (
                  <label>
                    دانشکده
                    <select
                      value={faculty}
                      onChange={(event) => {
                        setFaculty(event.target.value);
                        setDepartment("");
                      }}
                    >
                      <option value="">همهٔ مجاز</option>
                      {view.faculties.map((item) => (
                        <option key={String(item.id)} value={String(item.id)}>
                          {item.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {view.departments.length > 0 && (
                  <label>
                    گروه آموزشی
                    <select
                      value={department}
                      onChange={(event) => setDepartment(event.target.value)}
                    >
                      <option value="">همهٔ مجاز</option>
                      {view.departments.map((item) => (
                        <option key={String(item.id)} value={String(item.id)}>
                          {item.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </>
            )}
            <button type="button" disabled={pending} onClick={refresh}>
              به‌روزرسانی
            </button>
            {error && (
              <button
                type="button"
                onClick={() => {
                  setRole("");
                  reset();
                  refresh();
                }}
              >
                بازنشانی نما
              </button>
            )}
          </div>
          {role === "platform_admin" && index.platform && !pending && (
            <>
              <p role="status">پایگاه داده در دسترس است.</p>
              <Grid
                title="راه‌اندازی دانشگاه‌ها"
                rows={index.platform.universities}
              />
              <form
                className="dashboard-filters"
                onSubmit={(event) => void submit(event, true)}
              >
                <label>
                  نام دانشگاه
                  <input required name="name" maxLength={160} />
                </label>
                <label>
                  کد دانشگاه
                  <input required name="code" maxLength={32} dir="ltr" />
                </label>
                <button disabled={busy}>ثبت دانشگاه</button>
              </form>
            </>
          )}
          {!pending && !view && !role && (
            <p role="status">
              {index.universities.length || index.platform
                ? "نقش و دانشگاه را انتخاب کنید."
                : "هیچ نقش فعالی برای این حساب ثبت نشده است."}
            </p>
          )}
          {view && viewKey === selection && !pending && (
            <>
              <p role="status">{states[view.status]}</p>
              <p>
                زمان خواندن داده‌ها{" "}
                <time dateTime={view.generated_at}>
                  {zoned(view.generated_at)}
                </time>
              </p>
              {view.source_updated_at && (
                <p>
                  زمان ثبت منبع{" "}
                  <time dateTime={view.source_updated_at}>
                    {zoned(view.source_updated_at)}
                  </time>
                </p>
              )}
              {Object.keys(view.metrics).length > 0 && (
                <Grid title="شاخص‌های نیم‌سال" rows={[view.metrics]} />
              )}
              {view.sections.scope_limited === true && (
                <p>شواهد سراسری برای این محدوده در دسترس نیست.</p>
              )}
              <WorkflowLinks
                view={view}
                base={{ university, semester: term, department, role }}
              />
              {Object.entries(view.sections).map(([name, data]) =>
                Array.isArray(data) && name in labels ? (
                  <Grid key={name} title={name} rows={data} />
                ) : null,
              )}
              {view.sections.availability && (
                <Availability
                  path={
                    "/universities/" +
                    university +
                    "/semesters/" +
                    term +
                    "/scheduling/me/availability"
                  }
                  data={view.sections.availability}
                  refresh={refresh}
                />
              )}
            </>
          )}
        </>
      )}
    </main>
  );
}

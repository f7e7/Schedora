import { useRef, useState, type FormEvent } from "react";
import CalendarPanel from "./calendar-panel";
import {
  canonicalDate,
  latinDigits,
  LocalizedError,
  number,
  persianInput,
  publicError,
} from "./locale";

type FieldInfo = { type: string; required: boolean; reference: string | null };
type Catalog = {
  key: string;
  title: string;
  fields: Record<string, FieldInfo>;
  read_only: boolean;
};
type Entry = { id: string; revision: number } & Record<string, unknown>;
type Command = {
  catalog: string;
  action: "create" | "update" | "archive";
  id?: string;
  revision?: number;
  values?: Record<string, unknown>;
};
type Issue = { row: number; code: string; field: string | null };
type WorkbookTemplate = {
  key: string;
  catalog: string;
  title: string;
  version: number;
  filters: Record<string, FieldInfo>;
  exportable: boolean;
};
type Preview = {
  status: string;
  applied: number;
  count?: number;
  preview_id?: string;
  commands?: Command[];
  issues?: Issue[];
  report_id?: string;
  rows?: { row: number; valid: boolean; values: Record<string, string> }[];
};

const calendarChoices: Record<string, Record<string, string>> = {
  "academic_weeks.is_teaching": { true: "آموزشی", false: "غیرآموزشی" },
  "academic_weeks.parity": { odd: "فرد", even: "زوج" },
  "calendar_days.kind": {
    instruction: "روز آموزشی",
    makeup: "جبرانی",
    holiday: "تعطیل رسمی",
    closure: "تعطیلی دانشگاه",
  },
  "recurring_sessions.pattern": {
    weekly: "هفتگی",
    odd: "هفته فرد",
    even: "هفته زوج",
    custom: "هفته‌های انتخابی",
    once: "یک‌باره",
  },
  "session_exceptions.action": { cancel: "لغو", reschedule: "جابه‌جایی" },
  "course_relationships.kind": {
    prerequisite: "پیش‌نیاز",
    corequisite: "هم‌نیاز",
    equivalency: "هم‌ارزی",
  },
  "curriculum_courses.requirement_kind": {
    required: "الزامی",
    elective: "اختیاری",
  },
  "session_components.kind": {
    theory: "نظری",
    practical: "عملی",
    laboratory: "آزمایشگاهی",
    workshop: "کارگاهی",
    hybrid: "ترکیبی",
  },
  "professor_qualifications.component_kind": {
    theory: "نظری",
    practical: "عملی",
    laboratory: "آزمایشگاهی",
    workshop: "کارگاهی",
    hybrid: "ترکیبی",
  },
  "teaching_spaces.kind": {
    classroom: "کلاس",
    laboratory: "آزمایشگاه",
    workshop: "کارگاه",
  },
  "student_subgroups.kind": { general: "عمومی", practical: "عملی" },
};

const labels: Record<string, string> = {
  code: "کد",
  name: "نام",
  title: "عنوان",
  display_name: "نام نمایشی",
  timezone: "منطقه زمانی",
  calendar_id: "شناسه تقویم",
  academic_week_id: "شناسه هفته آموزشی",
  recurring_session_id: "شناسه جلسه",
  number: "شماره هفته",
  parity: "زوج یا فرد",
  is_teaching: "هفته آموزشی",
  academic_date: "تاریخ آموزشی",
  weekday: "شماره روز هفته (دوشنبه ۱)",
  local_start: "ساعت شروع محلی",
  local_end: "ساعت پایان محلی",
  time_slot_id: "شناسه بازه زمانی",
  pattern: "الگوی تکرار",
  planned_minutes: "مدت جلسه به دقیقه",
  specific_date: "تاریخ جلسه یک‌باره",
  source_date: "تاریخ اصلی جلسه",
  replacement_date: "تاریخ جایگزین",
  replacement_start: "ساعت شروع جایگزین",
  replacement_minutes: "مدت جایگزین به دقیقه",
  action: "نوع استثنا",
  fold: "نوبت ساعت تکراری (۰ یا ۱)",
  faculty_id: "شناسه دانشکده",
  department_id: "شناسه گروه آموزشی",
  campus_id: "شناسه پردیس",
  educational_group_id: "شناسه واحد آموزشی",
  degree_level_id: "شناسه مقطع",
  program_id: "شناسه رشته",
  starts_on: "تاریخ شروع",
  ends_on: "تاریخ پایان",
  effective_on: "تاریخ اجرا",
  sequence: "شماره نسخه",
  academic_year_id: "شناسه سال تحصیلی",
  semester_id: "شناسه نیم‌سال",
  entry_year_id: "شناسه سال ورود",
  curriculum_version_id: "شناسه نسخه برنامه درسی",
  admission_cohort_id: "شناسه ورودی",
  course_id: "شناسه درس",
  related_course_id: "شناسه درس مرتبط",
  academic_credits: "واحد درسی",
  kind: "نوع",
  requirement_kind: "نوع درس",
  offering_id: "شناسه ارائه",
  section_id: "شناسه کلاس درسی",
  component_id: "شناسه جزء آموزشی",
  component_kind: "نوع جزء آموزشی",
  required_contact_minutes: "دقایق آموزشی لازم",
  professor_id: "شناسه استاد",
  student_id: "شناسه دانشجو",
  employment_id: "شناسه استخدام",
  employment_type_id: "شناسه نوع استخدام",
  valid_from: "اعتبار از",
  valid_until: "اعتبار تا",
  student_group_id: "شناسه گروه دانشجویی",
  subgroup_id: "شناسه زیرگروه",
  capacity: "ظرفیت",
  quantity: "تعداد",
  resource_id: "شناسه منبع",
  assignment_id: "شناسه تخصیص استاد",
  credits: "واحد موظفی",
  basis: "مبنای محاسبه",
};

const messages: Record<string, string> = {
  calendar_preview_changed:
    "تقویم تغییر کرده است. پیش‌نمایش را دوباره اجرا کنید.",
  calendar_has_conflicts: "تداخل‌ها و خطاهای تقویم را پیش از ثبت برطرف کنید.",
  calendar_has_occurrences:
    "برای تغییر منطقه زمانی یا پردیس، تقویم جدید بسازید.",
  calendar_date_outside_term: "تاریخ باید در بازه نیم‌سال باشد.",
  invalid_teaching_week: "بازه هفته آموزشی باید حداکثر هفت روز باشد.",
  duplicate_record: "رکوردی با همین مشخصات وجود دارد.",
  invalid_reference: "شناسه مرجع معتبر یا در دسترس نیست.",
  invalid_field: "قالب مقدار واردشده معتبر نیست.",
  required_field: "وارد کردن این مقدار الزامی است.",
  unknown_field: "این فیلد در فهرست تعریف نشده است.",
  stale_revision: "رکورد تغییر کرده است. فهرست را دوباره بارگیری کنید.",
  active_dependents: "رکوردهای فعال به این مورد وابسته‌اند.",
  pinned_curriculum:
    "برنامه درسی به یک ورودی متصل است. نسخه تازه‌ای ایجاد کنید.",
  unqualified_assignment:
    "صلاحیت یا حکم استخدامی استاد برای تاریخ‌های تدریس کافی نیست.",
  invalid_timezone: "منطقه زمانی معتبر نیست.",
  semester_outside_year: "تاریخ نیم‌سال باید داخل سال تحصیلی باشد.",
  occurrence_outside_term:
    "تغییر تاریخ، جلسه ثبت‌شده‌ای را از نیم‌سال خارج می‌کند.",
  immutable_field: "تغییر این شناسه برای رکورد موجود مجاز نیست.",
  not_found: "رکورد در دسترس نیست.",
  forbidden: "مجوز لازم برای این عملیات را ندارید.",
  invalid_credentials: "اطلاعات ورود صحیح نیست.",
  mfa_code_required: "کد احراز هویت را وارد کنید.",
  invalid_mfa_code: "کد احراز هویت معتبر نیست.",
  preview_changed: "پیش‌نمایش منقضی شده یا اطلاعات تغییر کرده است.",
  preview_consumed: "این پیش‌نمایش قبلاً ثبت شده است.",
  invalid_workbook: "فایل اکسل معتبر نیست.",
  invalid_workbook_headers: "ستون‌های فایل اکسل معتبر نیستند.",
  invalid_workbook_cell: "فایل شامل فرمول یا سلول خطادار است.",
  invalid_workbook_command: "دستور این ردیف معتبر نیست.",
  workbook_size: "حجم فایل اکسل بیش از حد مجاز است.",
  workbook_requires_one_sheet: "فایل اکسل باید یک برگه داشته باشد.",
  invalid_batch_size: "هر عملیات گروهی باید بین ۱ تا ۱۰۰ ردیف داشته باشد.",
  invalid_workbook_extension: "پسوند فایل باید ‎.xlsx باشد.",
  invalid_workbook_media_type: "نوع فایل اکسل معتبر نیست.",
  invalid_template_layout: "ساختار برگه‌های الگو معتبر نیست.",
  invalid_template_metadata: "اطلاعات شناسایی الگو معتبر نیست.",
  unsupported_template_version: "نسخه الگو پشتیبانی نمی‌شود.",
  missing_workbook_column: "ستون الزامی در فایل وجود ندارد.",
  wrong_template: "فایل متعلق به فهرست انتخاب‌شده نیست.",
  unsafe_workbook: "فایل شامل ماکرو، پیوند خارجی یا محتوای ناایمن است.",
  empty_workbook: "فایل اکسل ردیف داده ندارد.",
  export_too_large: "تعداد رکوردها زیاد است. فیلترهای محدودتری انتخاب کنید.",
  invalid_export_filter: "این فیلتر برای خروجی معتبر نیست.",
  validation_error: "ورودی‌های فرم را بررسی کنید.",
  string_pattern_mismatch: "قالب مقدار واردشده معتبر نیست.",
  greater_than_equal: "مقدار واردشده کمتر از حد مجاز است.",
  session_required: "نشست پایان یافته است. دوباره وارد سامانه شوید.",
};

function message(code: string, field?: string | null) {
  const text =
    messages[code] ?? "عملیات انجام نشد. ورودی‌ها و دسترسی را بررسی کنید.";
  return field && labels[field] ? `${labels[field]} · ${text}` : text;
}

async function responseFor(
  path: string,
  options?: RequestInit,
): Promise<Response> {
  const response = await fetch(`/api/v1${path}`, options);
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      code?: string;
      fields?: { location?: string[]; code?: string }[];
    };
    const fields = Object.fromEntries(
      (body.fields ?? []).flatMap((issue) => {
        const field = issue.location?.at(-1);
        return field ? [[field, message(issue.code ?? body.code ?? "")]] : [];
      }),
    );
    throw new LocalizedError(
      message(body.code ?? "", body.fields?.[0]?.location?.at(-1)),
      fields,
    );
  }
  return response;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await responseFor(path, options);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

async function download(path: string, name: string, options?: RequestInit) {
  const response = await responseFor(path, options);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function Admin() {
  const [csrf, setCsrf] = useState("");
  const [tenant, setTenant] = useState("");
  const [catalogs, setCatalogs] = useState<Catalog[]>([]);
  const [templates, setTemplates] = useState<WorkbookTemplate[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const email = String(form.get("email") ?? "");
      const password = String(form.get("password") ?? "");
      const otp = String(form.get("otp") ?? "");
      const id = String(form.get("university") ?? "").trim();
      const result = email
        ? await request<{ csrf_token: string }>("/auth/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, password, ...(otp ? { otp } : {}) }),
          })
        : await request<{ csrf_token: string }>("/auth/session");
      const base = `/universities/${encodeURIComponent(id)}/admin`;
      const [selected, workbooks] = await Promise.all([
        request<Catalog[]>(`${base}/catalogs`),
        request<WorkbookTemplate[]>(`${base}/excel/templates`),
      ]);
      setTenant(id);
      setCatalogs(selected);
      setTemplates(workbooks);
      setCsrf(result.csrf_token);
    } catch (failure) {
      setError(publicError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main-content" tabIndex={-1}>
      <header>
        <a href="/">خانه</a>
        <h1>مدیریت داده‌های دانشگاه</h1>
      </header>
      {csrf ? (
        <Workspace
          tenant={tenant}
          catalogs={catalogs}
          templates={templates}
          csrf={csrf}
          onExit={() => setCsrf("")}
        />
      ) : (
        <section>
          <form onSubmit={load}>
            <label>
              شناسه دانشگاه{" "}
              <input
                name="university"
                dir="ltr"
                required
                defaultValue={
                  new URLSearchParams(location.search).get("university") ?? ""
                }
              />
            </label>
            <label>
              رایانامه{" "}
              <input
                name="email"
                type="email"
                dir="ltr"
                autoComplete="username"
              />
            </label>
            <label>
              گذرواژه{" "}
              <input
                name="password"
                type="password"
                autoComplete="current-password"
              />
            </label>
            <label>
              کد احراز هویت{" "}
              <input
                name="otp"
                dir="ltr"
                inputMode="numeric"
                autoComplete="one-time-code"
              />
            </label>
            <button disabled={busy}>ورود به مدیریت</button>
          </form>
          {error && <p role="alert">{error}</p>}
        </section>
      )}
    </main>
  );
}

function Workspace({
  tenant,
  catalogs,
  templates,
  csrf,
  onExit,
}: {
  tenant: string;
  catalogs: Catalog[];
  templates: WorkbookTemplate[];
  csrf: string;
  onExit: () => void;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [records, setRecords] = useState<Entry[]>([]);
  const [entry, setEntry] = useState<Entry>();
  const [page, setPage] = useState(0);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [archive, setArchive] = useState<Entry>();
  const confirmation = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<Preview>();
  const template = templates.find((item) => item.catalog === catalog?.key);
  const base = `/universities/${encodeURIComponent(tenant)}/admin`;
  const headers = { "Content-Type": "application/json", "X-CSRF-Token": csrf };

  async function perform(task: () => Promise<void>) {
    setBusy(true);
    setStatus("");
    setError("");
    setFieldErrors({});
    try {
      await task();
    } catch (failure) {
      setError(publicError(failure));
      if (failure instanceof LocalizedError) {
        setFieldErrors(failure.fields);
        const field = Object.keys(failure.fields)[0];
        if (field) document.getElementById(`catalog-${field}`)?.focus();
      }
    } finally {
      setBusy(false);
    }
  }

  async function load(selected: Catalog, offset = 0) {
    const found = await request<Entry[]>(
      `${base}/catalogs/${selected.key}?offset=${offset}`,
    );
    setCatalog(selected);
    setRecords(found);
    setPage(offset);
    setEntry(undefined);
  }

  function save(event: FormEvent<HTMLFormElement>, selected: Catalog) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void perform(async () => {
      const values: Record<string, unknown> = {};
      for (const [key, field] of Object.entries(selected.fields)) {
        const input = String(form.get(key) ?? "").trim();
        let value = input;
        if (input && field.type === "date") {
          const date = canonicalDate(input);
          if (!date) {
            const text = "تاریخ شمسی معتبر را با قالب سال/ماه/روز وارد کنید.";
            throw new LocalizedError(text, { [key]: text });
          }
          value = date;
        } else if (["int", "Decimal", "time"].includes(field.type)) {
          value = latinDigits(input).replaceAll("٫", ".");
        }
        values[key] = value || (field.required ? "" : null);
      }
      await request(
        `${base}/catalogs/${selected.key}${entry ? `/${entry.id}` : ""}`,
        {
          method: entry ? "PATCH" : "POST",
          headers,
          body: JSON.stringify({
            values,
            ...(entry ? { revision: entry.revision } : {}),
          }),
        },
      );
      await load(selected, page);
      setStatus("رکورد ذخیره شد.");
    });
  }

  function upload(event: FormEvent<HTMLFormElement>, selected: Catalog) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("workbook");
    if (!(file instanceof File) || !file.size) return;
    setPreview(undefined);
    void perform(async () => {
      const path = template
        ? `${base}/excel/imports/preview?template=${template.key}`
        : `${base}/bulk/excel/${selected.key}`;
      setPreview(
        await request<Preview>(path, {
          method: "POST",
          headers: {
            "X-CSRF-Token": csrf,
            ...(template
              ? { "X-Workbook-Name": encodeURIComponent(file.name) }
              : {}),
          },
          body: file,
        }),
      );
    });
  }

  function exportRows(
    event: FormEvent<HTMLFormElement>,
    selected: WorkbookTemplate,
  ) {
    event.preventDefault();
    const filters = Object.fromEntries(
      Array.from(new FormData(event.currentTarget).entries())
        .map(([key, value]) => [key, String(value).trim()])
        .filter(([, value]) => value),
    );
    void perform(() =>
      download(
        `${base}/excel/exports/${selected.key}`,
        `${selected.key}-export.xlsx`,
        { method: "POST", headers, body: JSON.stringify({ filters }) },
      ),
    );
  }

  return (
    <div className="academic-workspace">
      <section>
        <label>
          فهرست داده‌ها
          <select
            value={catalog?.key ?? ""}
            disabled={busy}
            onChange={(event) => {
              const selected = catalogs.find(
                (item) => item.key === event.target.value,
              );
              if (selected) {
                setPreview(undefined);
                void perform(() => load(selected));
              }
            }}
          >
            <option value="" disabled>
              انتخاب فهرست
            </option>
            {catalogs.map((item) => (
              <option key={item.key} value={item.key}>
                {item.title}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void perform(async () => {
              await request("/auth/logout", { method: "POST", headers });
              onExit();
            })
          }
        >
          خروج
        </button>
        {error && <p role="alert">{error}</p>}
        {status && <p role="status">{status}</p>}
      </section>
      {catalog && (
        <>
          <section aria-label="رکوردها">
            <h2>{catalog.title}</h2>
            {records.length === 0 && <p>رکوردی در این صفحه نیست.</p>}
            <ul className="record-list">
              {records.map((item) => (
                <li key={item.id}>
                  <button type="button" onClick={() => setEntry(item)}>
                    <bdi>
                      {String(
                        item.name ??
                          item.title ??
                          item.display_name ??
                          item.code ??
                          item.id,
                      )}
                    </bdi>
                  </button>
                  <code dir="ltr">{item.id}</code>
                </li>
              ))}
            </ul>
            <div className="record-actions">
              <button
                type="button"
                disabled={busy || page === 0}
                onClick={() => void perform(() => load(catalog, page - 50))}
              >
                صفحه قبل
              </button>
              <button
                type="button"
                disabled={busy || records.length < 50}
                onClick={() => void perform(() => load(catalog, page + 50))}
              >
                صفحه بعد
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void perform(() => load(catalog, page))}
              >
                بارگیری دوباره
              </button>
            </div>
          </section>
          <section>
            <h2>{entry ? "ویرایش رکورد" : "رکورد جدید"}</h2>
            <form
              key={`${catalog.key}:${entry?.id ?? "new"}`}
              onSubmit={(event) => save(event, catalog)}
            >
              {Object.entries(catalog.fields).map(([key, field]) => {
                const choices = calendarChoices[`${catalog.key}.${key}`];
                const value = String(
                  entry?.[key] ?? (field.type === "bool" ? true : ""),
                );
                return (
                  <label key={key}>
                    {labels[key] ?? "مقدار"}
                    {choices ? (
                      <select
                        id={`catalog-${key}`}
                        aria-invalid={Boolean(fieldErrors[key])}
                        aria-describedby={
                          fieldErrors[key] ? `catalog-error-${key}` : undefined
                        }
                        name={key}
                        required={field.required}
                        disabled={catalog.read_only}
                        defaultValue={value}
                      >
                        <option value="">انتخاب کنید</option>
                        {value === "derived" && (
                          <option value="derived">روز تولیدشده</option>
                        )}
                        {Object.entries(choices).map(([choice, label]) => (
                          <option key={choice} value={choice}>
                            {label}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        id={`catalog-${key}`}
                        aria-invalid={Boolean(fieldErrors[key])}
                        aria-describedby={
                          fieldErrors[key] ? `catalog-error-${key}` : undefined
                        }
                        name={key}
                        required={field.required}
                        readOnly={catalog.read_only}
                        dir={
                          field.reference || field.type !== "str"
                            ? "ltr"
                            : "auto"
                        }
                        type={field.type === "time" ? field.type : "text"}
                        step={field.type === "time" ? 1 : undefined}
                        inputMode={
                          ["int", "Decimal"].includes(field.type)
                            ? "decimal"
                            : "text"
                        }
                        placeholder={
                          field.type === "date" ? "۱۴۰۴/۰۱/۰۱" : undefined
                        }
                        defaultValue={
                          field.type === "date" ? persianInput(value) : value
                        }
                      />
                    )}
                    {fieldErrors[key] && (
                      <span className="field-error" id={`catalog-error-${key}`}>
                        {fieldErrors[key]}
                      </span>
                    )}
                  </label>
                );
              })}
              {!catalog.read_only && <button disabled={busy}>ذخیره</button>}
              {entry && !catalog.read_only && (
                <div className="record-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setEntry(undefined)}
                  >
                    رکورد جدید
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setArchive(entry);
                      confirmation.current?.showModal();
                    }}
                  >
                    بایگانی
                  </button>
                </div>
              )}
            </form>
          </section>
          {catalog.key === "academic_calendars" &&
            entry &&
            !catalog.read_only && (
              <CalendarPanel
                key={entry.id}
                path={`${base}/calendars/${entry.id}/occurrences`}
                headers={headers}
                busy={busy}
                perform={perform}
                request={request}
              />
            )}
          {!catalog.read_only && catalog.key !== "universities" && (
            <section>
              <h2>ورود گروهی از اکسل</h2>
              {template && (
                <p>
                  <a href={`/api/v1${base}/excel/templates/${template.key}`}>
                    دریافت الگوی نسخه {template.version}
                  </a>
                </p>
              )}
              <form onSubmit={(event) => upload(event, catalog)}>
                <label>
                  فایل اکسل{" "}
                  <input name="workbook" type="file" accept=".xlsx" required />
                </label>
                <button disabled={busy}>پیش‌نمایش</button>
              </form>
              {preview?.issues && (
                <ul role="alert">
                  {preview.issues.map((issue) => (
                    <li key={issue.row}>
                      ردیف {number(issue.row)} ·{" "}
                      {message(issue.code, issue.field)}
                    </li>
                  ))}
                </ul>
              )}
              {preview?.report_id && (
                <p>
                  <a href={`/api/v1${base}/excel/reports/${preview.report_id}`}>
                    دریافت گزارش خطا
                  </a>
                </p>
              )}
              {preview?.rows && (
                <ul
                  className="batch-review"
                  aria-label="نتیجه اعتبارسنجی ردیف‌ها"
                >
                  {preview.rows.map((row) => (
                    <li key={row.row}>
                      ردیف {number(row.row)} · {row.valid ? "معتبر" : "نامعتبر"}{" "}
                      ·{" "}
                      {Object.entries(row.values).map(([key, value]) => (
                        <span key={key}>
                          {" "}
                          · {labels[key] ?? "مقدار"} <bdi>{value}</bdi>
                        </span>
                      ))}
                    </li>
                  ))}
                </ul>
              )}
              {preview?.commands && !preview.rows && (
                <ol className="batch-review">
                  {preview.commands.map((command, index) => (
                    <li key={index}>
                      {
                        {
                          create: "ایجاد",
                          update: "ویرایش",
                          archive: "بایگانی",
                        }[command.action]
                      }
                      {" · "}
                      {Object.entries(command.values ?? {})
                        .map(
                          ([key, value]) =>
                            `${labels[key] ?? "مقدار"} ${String(value)}`,
                        )
                        .join("، ")}
                      {command.id && <code dir="ltr">{command.id}</code>}
                    </li>
                  ))}
                </ol>
              )}
              {preview?.preview_id && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void perform(async () => {
                      const result = await request<Preview>(
                        `${base}/bulk/confirm`,
                        {
                          method: "POST",
                          headers,
                          body: JSON.stringify({
                            preview_id: preview.preview_id,
                            commands: preview.commands,
                          }),
                        },
                      );
                      if (result.issues && preview.rows) {
                        result.issues = result.issues.map((issue) => ({
                          ...issue,
                          row: preview.rows?.[issue.row - 1]?.row ?? issue.row,
                        }));
                      }
                      setPreview(result);
                      if (result.status === "committed") {
                        await load(catalog);
                        setStatus(`${number(result.applied)} رکورد ثبت شد.`);
                      } else {
                        setStatus("هیچ رکوردی ثبت نشد.");
                      }
                    })
                  }
                >
                  تأیید و ثبت {number(preview.count ?? 0)} رکورد
                </button>
              )}
            </section>
          )}
          {template?.exportable && (
            <section>
              <h2>خروجی اکسل · {template.title}</h2>
              <form
                key={template.key}
                onSubmit={(event) => exportRows(event, template)}
              >
                {Object.keys(template.filters).map((field) => (
                  <label key={field}>
                    {labels[field] ?? "مقدار فیلتر"}
                    <input name={field} dir="ltr" />
                  </label>
                ))}
                <button disabled={busy}>دریافت خروجی</button>
              </form>
            </section>
          )}
        </>
      )}
      <dialog
        ref={confirmation}
        aria-labelledby="archive-title"
        onClose={() => setArchive(undefined)}
      >
        <h2 id="archive-title">بایگانی رکورد</h2>
        <p>این رکورد بایگانی شود؟</p>
        <div className="record-actions">
          <button
            type="button"
            autoFocus
            onClick={() => confirmation.current?.close()}
          >
            انصراف
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (!archive || !catalog) return;
              confirmation.current?.close();
              void perform(async () => {
                await request(
                  `${base}/catalogs/${catalog.key}/${archive.id}?revision=${archive.revision}`,
                  {
                    method: "DELETE",
                    headers,
                  },
                );
                await load(catalog, page);
                setStatus("رکورد بایگانی شد.");
              });
            }}
          >
            تأیید بایگانی
          </button>
        </div>
      </dialog>
    </div>
  );
}

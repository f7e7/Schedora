import { useState, type FormEvent } from "react";

type Placement = {
  occurrence_id: string;
  space_id: string;
  starts_at: string;
  ends_at: string;
};
type Validation = {
  valid: boolean;
  complete: boolean;
  within_negotiable_budget: boolean;
  hard_violations: { explanation_fa: string; occurrence_ids: string[] }[];
  omissions: { explanation_fa: string }[];
};
type Fields =
  | "lock_occurrence"
  | "lock_time"
  | "lock_room"
  | "lock_instructor"
  | "lock_resources";
const fieldLabels: Record<Fields, string> = {
  lock_occurrence: "جلسه",
  lock_time: "زمان",
  lock_room: "اتاق",
  lock_instructor: "مدرس",
  lock_resources: "تخصیص منابع",
};
const fields = Object.keys(fieldLabels) as Fields[];
type Lock = Record<Fields, boolean> & {
  id: string;
  occurrence_id: string;
  revision_id: string;
  revision: number;
  owner_id: string | null;
  reason: string | null;
};
type PreviewChange = {
  occurrence_id?: string;
  id?: string;
  record_type?: string;
  before: unknown;
  after: unknown;
};
type Draft = {
  id: string;
  snapshot_id: string;
  snapshot_digest: string;
  placements: Placement[];
  validation: Validation;
  locks: Lock[];
  history: {
    before_revision_id: string;
    after_revision_id: string;
    reason: string;
    created_at: string;
  }[];
};
type Preview = {
  accepted: boolean;
  created: boolean;
  revision_id?: string;
  validation: Validation;
  placements: Placement[];
  changes: PreviewChange[];
};

const uuid = "[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const localDate = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "medium",
  timeStyle: "short",
});
const errors: Record<string, string> = {
  stale_draft_revision:
    "این نسخه قبلاً ویرایش شده است. نسخهٔ تازه را از تاریخچه باز کنید.",
  stale_draft_snapshot:
    "ورودی نسخه تغییر کرده است. اطلاعات را دوباره دریافت کنید.",
  stale_verification_snapshot: "نسخهٔ ثابت ورودی پیشنهادی دیگر به‌روز نیست.",
  stale_lock_revision: "قفل تغییر کرده است. نسخه را دوباره دریافت کنید.",
  invalid_lock_source: "برنامهٔ مرجع برای ثبت این قفل معتبر نیست.",
  explicit_verification_snapshot_required:
    "برای تغییر مصوب مدرس یا منابع، شناسهٔ ورودی ثابت تازه را وارد کنید.",
  draft_obligations_changed: "تعهدات یا دامنهٔ این نسخه تغییر کرده‌اند.",
  not_found: "رکورد یافت نشد یا اجازهٔ دسترسی ندارید.",
};

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { code?: string };
    throw new Error(
      errors[body.code ?? ""] ??
        "درخواست انجام نشد. ورودی‌ها و دسترسی را بررسی کنید.",
    );
  }
  return (await response.json()) as T;
}

function ValidationSummary({ value }: { value: Validation }) {
  return (
    <div>
      <p>{value.valid ? "قیود سخت برقرارند." : "قید سخت نقض شده است."}</p>
      <p>{value.complete ? "پوشش کامل است." : "پوشش جلسات کامل نیست."}</p>
      <p>
        {value.within_negotiable_budget
          ? "در سقف تعارض‌های مجاز است."
          : "از سقف تعارض‌های مجاز عبور کرده است."}
      </p>
      <ul>
        {[...value.hard_violations, ...value.omissions].map((item, index) => (
          <li key={index}>{item.explanation_fa}</li>
        ))}
      </ul>
    </div>
  );
}

export default function TimetableEditor() {
  const params = new URLSearchParams(location.search);
  const [university, setUniversity] = useState(params.get("university") ?? "");
  const [semester, setSemester] = useState(params.get("semester") ?? "");
  const [revision, setRevision] = useState(params.get("revision") ?? "");
  const [context, setContext] = useState("");
  const [draft, setDraft] = useState<Draft>();
  const [occurrence, setOccurrence] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function run(operation: () => Promise<void>) {
    setPending(true);
    setError("");
    setMessage("");
    try {
      await operation();
    } catch (problem) {
      setError(
        problem instanceof Error
          ? problem.message
          : "ارتباط با سامانه برقرار نشد.",
      );
    } finally {
      setPending(false);
    }
  }

  async function load(base: string, id: string) {
    const fresh = await json<Draft>(
      await fetch(`${base}/revisions/${id}/draft`, { cache: "no-store" }),
    );
    setDraft(fresh);
    setRevision(fresh.id);
    setContext(base);
    setPreview(undefined);
  }

  async function post<T>(url: string, data: object) {
    const { csrf_token } = await json<{ csrf_token: string }>(
      await fetch("/api/v1/auth/session"),
    );
    return json<T>(
      await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf_token,
        },
        body: JSON.stringify(data),
      }),
    );
  }

  function open(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const base = `/api/v1/universities/${encodeURIComponent(university)}/semesters/${encodeURIComponent(semester)}/scheduling`;
    void run(async () => {
      setDraft(undefined);
      await load(base, encodeURIComponent(revision));
      setOccurrence("");
    });
  }

  function propose(event: FormEvent<HTMLFormElement>, current: Draft) {
    event.preventDefault();
    const button = (event.nativeEvent as SubmitEvent).submitter;
    const save = button instanceof HTMLButtonElement && button.value === "save";
    const form = new FormData(event.currentTarget);
    const start = String(form.get("starts_at") ?? "");
    const room = String(form.get("room") ?? "");
    const snapshot = String(form.get("verification_snapshot_id") ?? "");
    void run(async () => {
      setPreview(undefined);
      const result = await post<Preview>(
        `${context}/revisions/${current.id}/draft${save ? "" : "/preview"}`,
        {
          expected_snapshot_digest: current.snapshot_digest,
          reason: form.get("reason"),
          ...(snapshot ? { verification_snapshot_id: snapshot } : {}),
          changes:
            start || room
              ? [
                  {
                    occurrence_id: occurrence,
                    ...(start
                      ? { starts_at: new Date(start).toISOString() }
                      : {}),
                    ...(room ? { space_id: room } : {}),
                  },
                ]
              : [],
        },
      );
      if (result.created && result.revision_id) {
        await load(context, result.revision_id);
        setMessage("نسخهٔ تازه ذخیره شد.");
      } else {
        setPreview(result);
        setMessage(
          result.accepted
            ? "اعتبارسنجی انجام شد."
            : "اصلاح پیشنهادی قابل ذخیره نیست.",
        );
      }
    });
  }

  function setLock(
    event: FormEvent<HTMLFormElement>,
    current: Draft,
    active?: Lock,
  ) {
    event.preventDefault();
    const trigger = (event.nativeEvent as SubmitEvent).submitter;
    const release =
      trigger instanceof HTMLButtonElement && trigger.value === "release";
    const form = new FormData(event.currentTarget);
    void run(async () => {
      await post<Lock>(`${context}/locks`, {
        revision_id: release ? active?.revision_id : current.id,
        occurrence_id: occurrence,
        expected_revision: active?.revision ?? 0,
        expected_lock_id: active?.id,
        action: release ? "release" : "set",
        reason: form.get("reason"),
        ...Object.fromEntries(
          fields.map((field) => [field, !release && form.has(field)]),
        ),
      });
      await load(context, current.id);
      setMessage(release ? "قفل برداشته شد." : "قفل ذخیره شد.");
    });
  }

  const selected = draft?.placements.find(
    (item) => item.occurrence_id === occurrence,
  );
  const active = draft?.locks.find((lock) => lock.occurrence_id === occurrence);
  const after = preview?.placements.find(
    (item) => item.occurrence_id === occurrence,
  );
  return (
    <main dir="rtl" className="academic-workspace timetable-editor">
      <header>
        <h1>ویرایش دستی برنامهٔ درسی</h1>
        <a href="/admin">ورود و مدیریت داده‌ها</a>
      </header>
      <form onSubmit={open}>
        <label>
          شناسهٔ دانشگاه
          <input
            required
            dir="ltr"
            pattern={uuid}
            value={university}
            onChange={(event) => setUniversity(event.target.value)}
          />
        </label>
        <label>
          شناسهٔ نیم‌سال
          <input
            required
            dir="ltr"
            pattern={uuid}
            value={semester}
            onChange={(event) => setSemester(event.target.value)}
          />
        </label>
        <label>
          شناسهٔ نسخهٔ برنامه
          <input
            required
            dir="ltr"
            pattern={uuid}
            value={revision}
            onChange={(event) => setRevision(event.target.value)}
          />
        </label>
        <button disabled={pending}>بازکردن پیش‌نویس</button>
      </form>
      {pending && <p role="status">در حال بررسی</p>}
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {draft && (
        <>
          <section aria-labelledby="schedule-heading">
            <h2 id="schedule-heading">برنامهٔ فعلی</h2>
            <label>
              جلسهٔ مورد ویرایش
              <select
                value={occurrence}
                onChange={(event) => {
                  setOccurrence(event.target.value);
                  setPreview(undefined);
                }}
              >
                <option value="">انتخاب جلسه</option>
                {draft.placements.map((row) => (
                  <option key={row.occurrence_id} value={row.occurrence_id}>
                    {localDate.format(new Date(row.starts_at))} ·{" "}
                    {row.occurrence_id}
                  </option>
                ))}
              </select>
            </label>
            {selected && (
              <p>
                اتاق فعلی <bdi>{selected.space_id}</bdi>
              </p>
            )}
            <details>
              <summary>اعتبارسنجی نسخهٔ فعلی</summary>
              <ValidationSummary value={draft.validation} />
            </details>
          </section>
          {selected && (
            <>
              <section>
                <h2>تغییر پیشنهادی</h2>
                <form
                  key={`${draft.id}-${occurrence}`}
                  onSubmit={(event) => propose(event, draft)}
                >
                  <label>
                    زمان شروع جدید به وقت دستگاه
                    <input type="datetime-local" name="starts_at" />
                  </label>
                  <label>
                    شناسهٔ اتاق جدید
                    <input dir="ltr" pattern={uuid} name="room" />
                  </label>
                  <label>
                    شناسهٔ ورودی ثابت تازه برای تغییر مصوب مدرس یا منابع
                    <input
                      dir="ltr"
                      pattern={uuid}
                      name="verification_snapshot_id"
                    />
                  </label>
                  <label>
                    دلیل ویرایش
                    <input required maxLength={1000} name="reason" />
                  </label>
                  <button disabled={pending} value="preview">
                    پیش‌نمایش و اعتبارسنجی
                  </button>
                  <button disabled={pending} value="save">
                    ذخیرهٔ نسخهٔ تازه
                  </button>
                </form>
                {preview && (
                  <div aria-label="نتیجهٔ اعتبارسنجی">
                    <ValidationSummary value={preview.validation} />
                    {after && (
                      <p>
                        زمان پیشنهادی{" "}
                        {localDate.format(new Date(after.starts_at))} · اتاق{" "}
                        <bdi>{after.space_id}</bdi>
                      </p>
                    )}
                    <p>
                      {preview.changes.length.toLocaleString("fa-IR")} تغییر
                    </p>
                    {preview.changes.length > 0 && (
                      <details>
                        <summary>جلسات و داده‌های تحت تأثیر</summary>
                        {preview.changes.map((change, index) => (
                          <div key={index}>
                            <p>
                              <bdi>
                                {change.occurrence_id ??
                                  change.id ??
                                  change.record_type}
                              </bdi>
                            </p>
                            <dl>
                              <dt>پیش از تغییر</dt>
                              <dd>
                                <code>{JSON.stringify(change.before)}</code>
                              </dd>
                              <dt>پس از تغییر</dt>
                              <dd>
                                <code>{JSON.stringify(change.after)}</code>
                              </dd>
                            </dl>
                          </div>
                        ))}
                      </details>
                    )}
                  </div>
                )}
              </section>
              <section>
                <h2>قفل‌های جلسه</h2>
                {active && (
                  <p>
                    دلیل فعلی {active.reason ?? "ثبت نشده"} · مالک{" "}
                    <bdi>{active.owner_id ?? "—"}</bdi>
                  </p>
                )}
                <form
                  key={`${occurrence}-${active?.revision ?? 0}`}
                  onSubmit={(event) => setLock(event, draft, active)}
                >
                  <fieldset>
                    <legend>فیلدهای قفل‌شده</legend>
                    {fields.map((field) => (
                      <label key={field}>
                        <span>
                          <input
                            type="checkbox"
                            name={field}
                            defaultChecked={active?.[field]}
                          />{" "}
                          {fieldLabels[field]}
                        </span>
                      </label>
                    ))}
                  </fieldset>
                  <label>
                    دلیل تغییر قفل
                    <input required maxLength={1000} name="reason" />
                  </label>
                  <button disabled={pending}>ثبت قفل</button>
                  {active && (
                    <button disabled={pending} value="release">
                      برداشتن قفل
                    </button>
                  )}
                </form>
              </section>
            </>
          )}
          <section>
            <h2>تاریخچهٔ نسخه</h2>
            {draft.history.length === 0 && (
              <p>این نسخه هنوز ویرایشی در تاریخچه ندارد.</p>
            )}
            <ul>
              {draft.history.map((item) => (
                <li key={item.after_revision_id}>
                  <p>
                    {item.reason} ·{" "}
                    {localDate.format(new Date(item.created_at))}
                  </p>
                  <button
                    disabled={pending}
                    onClick={() =>
                      void run(() => load(context, item.before_revision_id))
                    }
                  >
                    بازکردن نسخهٔ پیشین
                  </button>{" "}
                  <button
                    disabled={pending}
                    onClick={() =>
                      void run(() => load(context, item.after_revision_id))
                    }
                  >
                    بازکردن نسخهٔ بعدی
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}

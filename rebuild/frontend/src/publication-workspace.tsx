import { useState } from "react";
import type { FormEvent } from "react";

type Approval = { submission_id: string; revision_id: string };
type Change = { occurrence_id: string };
type Publication = {
  id: string;
  revision_id: string;
  created_at: string;
  amendment?: { reason: string; affected: Change[] };
  placements?: { occurrence_id: string; starts_at: string; space_id: string }[];
};
type History = { active_id: string | null; history: Publication[] };
type Notice = { id: string; message_fa: string; delivered_at: string };

const reasons: Record<string, string> = {
  not_found: "رکورد یافت نشد یا دسترسی لازم را ندارید.",
  publication_active_stale:
    "انتشار فعال تغییر کرده است. سابقه را دوباره دریافت کنید.",
  publication_approval_required: "این نسخه تأیید دقیق ریاست دانشگاه را ندارد.",
  publication_approval_stale: "تأیید جدیدتری برای این نیم‌سال ثبت شده است.",
  publication_already_active: "این نسخه هم‌اکنون فعال است.",
  publication_policy_missing:
    "سیاست مصوب انتشار برای این نیم‌سال تعیین نشده است.",
  publication_policy_invalid: "سیاست مصوب انتشار داده‌های لازم را ندارد.",
  publication_policy_conflict: "سیاست‌های انتشار با یکدیگر تعارض دارند.",
  publication_policy_blocks: "سیاست مصوب اجازهٔ انتشار این برنامه را نمی‌دهد.",
  publication_policy_blocks_amendment: "سیاست مصوب اجازهٔ اصلاحیه نمی‌دهد.",
  publication_validation_failed:
    "برنامه در اعتبارسنجی مستقل کامل و معتبر نیست.",
  governance_composite_invalid: "ترکیب ناقص یا نامعتبر است.",
  governance_selections_stale: "انتخاب‌های گروه‌ها تغییر کرده‌اند.",
  governance_snapshot_stale:
    "ورودی‌های دانشگاه تغییر کرده‌اند. ترکیب تازه لازم است.",
  governance_snapshot_digest_mismatch:
    "اثر انگشت داده‌های برنامه مطابقت ندارد.",
  publication_amendment_required:
    "پیش از بررسی ریاست، اصلاحیه را برای انتشار فعال ثبت کنید.",
  publication_elapsed_change: "اصلاحیه جلسه‌ای را که آغاز شده تغییر می‌دهد.",
  publication_no_changes: "تغییری در جلسات آینده پیدا نشد.",
  publication_amendment_stale: "اصلاحیه با نسخهٔ بررسی‌شده مطابقت ندارد.",
  publication_amendment_exists: "این اصلاحیه قبلاً ثبت شده است.",
};
const stages = [
  ["pending", "در صف"],
  ["delivered", "تحویل‌شده"],
  ["failed", "ناموفق"],
  ["excluded", "حذف‌شده به‌دلیل پایان دسترسی"],
] as const;
const number = new Intl.NumberFormat("fa-IR");
const date = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "medium",
  timeStyle: "short",
});

async function request<T>(url: string, command?: object): Promise<T> {
  let init: RequestInit | undefined;
  if (command) {
    const session = await fetch("/api/v1/auth/session");
    if (!session.ok) throw new Error("برای ادامه وارد سامانه شوید.");
    const { csrf_token } = (await session.json()) as { csrf_token: string };
    init = {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrf_token,
      },
      body: JSON.stringify(command),
    };
  }
  const response = await fetch(url, init);
  const data = (await response.json().catch(() => ({}))) as { code?: string };
  if (!response.ok)
    throw new Error(reasons[data.code ?? ""] ?? "درخواست انجام نشد.");
  return data as T;
}

export default function PublicationWorkspace() {
  const query = new URLSearchParams(location.search);
  const [university, setUniversity] = useState(query.get("university") ?? "");
  const [semester, setSemester] = useState(query.get("semester") ?? "");
  const [history, setHistory] = useState<History>();
  const [detail, setDetail] = useState<Publication>();
  const [approval, setApproval] = useState<Approval>();
  const [status, setStatus] = useState<Record<string, number>>();
  const [notices, setNotices] = useState<Notice[]>();
  const [ready, setReady] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const base = `/api/v1/universities/${encodeURIComponent(university)}/semesters/${encodeURIComponent(semester)}/scheduling/publications`;
  const scoped = Boolean(university && semester);

  function reset() {
    setHistory(undefined);
    setDetail(undefined);
    setApproval(undefined);
    setNotices(undefined);
    setStatus(undefined);
    setReady(false);
    setError("");
    setMessage("");
  }

  async function run(action: () => Promise<void>) {
    setPending(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (problem) {
      setReady(false);
      setError(
        problem instanceof Error ? problem.message : "درخواست انجام نشد.",
      );
    } finally {
      setPending(false);
    }
  }

  async function loadHistory() {
    setReady(false);
    setHistory(await request<History>(base));
  }

  function publish(preview: boolean) {
    if (!history || !approval) return;
    void run(async () => {
      await request(preview ? `${base}/readiness` : base, {
        ...approval,
        expected_active_id: history.active_id,
      });
      if (preview) {
        setReady(true);
        setMessage("این نسخه آمادهٔ انتشار است.");
      } else {
        await loadHistory();
        setMessage("نسخهٔ تأییدشده منتشر شد.");
      }
    });
  }

  function amend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!history?.active_id) return;
    const form = new FormData(event.currentTarget);
    void run(async () => {
      const amendment = await request<{ affected: Change[] }>(
        `${base}/amendments`,
        {
          composite_id: form.get("composite"),
          revision_id: form.get("revision"),
          reason: form.get("reason"),
          expected_active_id: history.active_id,
        },
      );
      setMessage(
        `اصلاحیه برای ${number.format(amendment.affected.length)} جلسه ثبت شد. آن را از گردش‌کار بررسی به ریاست ارسال کنید.`,
      );
    });
  }

  return (
    <main dir="rtl" className="academic-workspace diagnostic-refs">
      <header>
        <h1>انتشار برنامهٔ نیم‌سال</h1>
        <a href="/scheduling/governance">انتخاب و بررسی برنامه</a>
      </header>
      <fieldset disabled={pending}>
        <legend>محدودهٔ نیم‌سال</legend>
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
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      <section>
        <h2>آمادگی انتشار</h2>
        <button
          disabled={!scoped || pending}
          onClick={() => void run(loadHistory)}
        >
          دریافت وضعیت و سابقه
        </button>
        <button
          disabled={!scoped || pending}
          onClick={() =>
            void run(async () => {
              setReady(false);
              const items = await request<Approval[]>(`${base}/approved`);
              setApproval(items[0]);
              if (!items[0]) setMessage("پیشنهاد تأییدشده‌ای وجود ندارد.");
            })
          }
        >
          دریافت آخرین تأیید
        </button>
        {approval && (
          <p>
            نسخهٔ تأییدشده <bdi>{approval.revision_id}</bdi>
          </p>
        )}
        <button
          disabled={!approval || !history || pending}
          onClick={() => publish(true)}
        >
          بررسی آمادگی
        </button>
        <button disabled={!ready || pending} onClick={() => publish(false)}>
          فعال‌سازی انتشار
        </button>
      </section>
      {history && (
        <section>
          <h2>انتشار فعال و سابقه</h2>
          {!history.active_id && <p>انتشار فعالی وجود ندارد.</p>}
          <ol>
            {history.history.map((item) => (
              <li key={item.id}>
                {item.id === history.active_id ? "فعال" : "جایگزین‌شده"} ·{" "}
                {date.format(new Date(item.created_at))} · نسخهٔ{" "}
                <bdi>{item.revision_id}</bdi>
                <button
                  disabled={pending}
                  onClick={() =>
                    void run(async () => {
                      setDetail(
                        await request<Publication>(`${base}/${item.id}`),
                      );
                    })
                  }
                >
                  مشاهدهٔ نسخه
                </button>
                {item.amendment && (
                  <details>
                    <summary>جزئیات اصلاحیه</summary>
                    <p>{item.amendment.reason}</p>
                    <ul>
                      {item.amendment.affected.map((change) => (
                        <li key={change.occurrence_id}>
                          <bdi>{change.occurrence_id}</bdi>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </li>
            ))}
          </ol>
          {detail?.placements && (
            <section>
              <h3>
                جلسات نسخهٔ <bdi>{detail.revision_id}</bdi>
              </h3>
              <ul>
                {detail.placements.map((row) => (
                  <li key={row.occurrence_id}>
                    <bdi>{row.occurrence_id}</bdi> ·{" "}
                    {date.format(new Date(row.starts_at))} · اتاق{" "}
                    <bdi>{row.space_id}</bdi>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </section>
      )}
      {history?.active_id && (
        <section>
          <h2>اصلاحیهٔ جلسات آینده</h2>
          <form onSubmit={amend}>
            <label>
              شناسهٔ ترکیب تازه
              <input
                name="composite"
                dir="ltr"
                defaultValue={query.get("composite") ?? ""}
                required
              />
            </label>
            <label>
              شناسهٔ نسخهٔ تازه
              <input
                name="revision"
                dir="ltr"
                defaultValue={query.get("revision") ?? ""}
                required
              />
            </label>
            <label>
              دلیل اصلاحیه
              <input name="reason" maxLength={1000} required />
            </label>
            <button disabled={pending}>ثبت اصلاحیه</button>
          </form>
        </section>
      )}
      <section>
        <h2>اعلان‌ها</h2>
        <button
          disabled={!scoped || pending}
          onClick={() =>
            void run(async () => {
              setNotices(await request<Notice[]>(`${base}/notifications`));
            })
          }
        >
          دریافت اعلان‌های من
        </button>
        <button
          disabled={!scoped || pending}
          onClick={() =>
            void run(async () => {
              setStatus(
                await request<Record<string, number>>(
                  `${base}/notification-status`,
                ),
              );
            })
          }
        >
          دریافت وضعیت تحویل
        </button>
        {notices &&
          (notices.length ? (
            <ul>
              {notices.map((notice) => (
                <li key={notice.id}>
                  {notice.message_fa} ·{" "}
                  {date.format(new Date(notice.delivered_at))}
                </li>
              ))}
            </ul>
          ) : (
            <p>اعلانی وجود ندارد.</p>
          ))}
        {status && (
          <ul>
            {stages.map(([id, label]) => (
              <li key={id}>
                {label} {number.format(status[id] ?? 0)}
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}

import { useState, type FormEvent } from "react";

type Placement = {
  occurrence_id: string;
  starts_at: string;
  ends_at: string;
  space_id: string;
};
type Issue = { explanation_fa: string; occurrence_ids: string[] };
type Selection = {
  department_id: string;
  revision_id: string;
  alternative_id: string;
  version: number;
  reason: string;
};
type Choice = {
  id: string;
  revision_id: string;
  rank: number;
  university_match_score: string | null;
  evidence: {
    native_status: string;
    model_digest: string;
    snapshot_digest: string;
  };
  placements: Placement[];
  conflicts: Issue[];
};
type Department = {
  alternatives: Choice[];
  selection: Selection | null;
  history: Selection[];
  department_workload: { instructor_id: string; allocated_credits: string }[];
};
type Composite = {
  id: string;
  revision_id: string | null;
  eligible: boolean;
  placements: Placement[];
  selection_pins: Selection[];
  coverage: {
    missing_departments: string[];
    missing_occurrences: string[];
    duplicate_occurrences: string[];
  };
  validation: {
    valid: boolean;
    complete: boolean;
    within_negotiable_budget: boolean;
    hard_violations: Issue[];
    negotiable_conflicts: Issue[];
  };
};
type Submission = {
  id: string;
  round_id?: string;
  revision_id: string;
  status: string;
  composite?: Composite;
  decision?: {
    reason: string | null;
    action: string;
    created_at: string;
  } | null;
  solver_evidence?: unknown;
  alternative_evidence?: unknown[];
  amendment?: {
    publication_id: string;
    reason: string;
    affected: { occurrence_id: string }[];
  } | null;
};

const uuid = "[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const numeric = new Intl.NumberFormat("fa-IR", { maximumFractionDigits: 2 });
const times = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});
const stages: Record<string, string> = {
  submitted: "در انتظار تصمیم",
  approve: "تأیید شد",
  reject: "رد شد",
  request_revision: "درخواست بازنگری",
  queued: "در صف حل",
  running: "حل‌گر در حال اجراست",
  finished: "اجرا پایان یافت",
};

const errors: Record<string, string> = {
  not_found: "دسترسی ندارید یا رکورد پیدا نشد.",
  stale_department_selection:
    "انتخاب گروه تغییر کرده است. گزینه‌ها را دوباره دریافت کنید.",
  governance_selections_stale:
    "انتخاب‌های گروه‌ها تغییر کرده‌اند. ترکیب تازه بسازید.",
  governance_snapshot_stale:
    "ورودی علمی یا قفل‌ها تغییر کرده‌اند. گزینه‌های تازه لازم است.",
  governance_composite_invalid: "ترکیب ناقص یا نامعتبر است و ارسال نمی‌شود.",
  governance_decision_stale:
    "برای این پیشنهاد تصمیمی ثبت شده یا شناسهٔ نسخه مطابقت ندارد.",
  governance_complete_alternatives_required:
    "اجرا باید دست‌کم دو گزینهٔ کامل و معتبر داشته باشد.",
  governance_review_pending: "پیشنهاد قبلی این دور هنوز در انتظار تصمیم است.",
  governance_already_submitted: "این نسخه قبلاً ارسال شده است.",
  publication_amendment_required:
    "برای جایگزینی انتشار فعال، ابتدا اصلاحیه را در صفحهٔ انتشار ثبت کنید.",
};

async function read<T>(response: Response): Promise<T> {
  const data = (await response.json().catch(() => ({}))) as { code?: string };
  if (!response.ok)
    throw new Error(errors[data.code ?? ""] ?? "درخواست انجام نشد.");
  return data as T;
}

function Placements({ rows }: { rows: Placement[] }) {
  return (
    <details>
      <summary>جلسات و اتاق‌ها به وقت هماهنگ جهانی</summary>
      <ol>
        {rows.map((row) => (
          <li key={row.occurrence_id}>
            <bdi>{row.occurrence_id}</bdi> ·{" "}
            {times.format(new Date(row.starts_at))} · اتاق{" "}
            <bdi>{row.space_id}</bdi>
          </li>
        ))}
      </ol>
    </details>
  );
}

function Issues({ rows }: { rows: Issue[] }) {
  return (
    rows.length > 0 && (
      <ul>
        {rows.map((issue, index) => (
          <li key={index}>
            {issue.explanation_fa}{" "}
            {issue.occurrence_ids.map((id) => (
              <bdi key={id}>{id} </bdi>
            ))}
          </li>
        ))}
      </ul>
    )
  );
}

function CompositeDetails({ data }: { data: Composite }) {
  return (
    <section>
      <h2>وضعیت ترکیب دانشگاه</h2>
      <p role="status">
        {data.eligible
          ? "ترکیب کامل و معتبر است."
          : "ترکیب برای ارسال آماده نیست."}
      </p>
      {data.revision_id && (
        <p>
          نسخهٔ دقیق <bdi>{data.revision_id}</bdi>
        </p>
      )}
      <ul>
        <li>
          گروه‌های بدون انتخاب{" "}
          {numeric.format(data.coverage.missing_departments.length)}
        </li>
        <li>
          جلسات جاافتاده{" "}
          {numeric.format(data.coverage.missing_occurrences.length)}
        </li>
        <li>
          جلسات تکراری{" "}
          {numeric.format(data.coverage.duplicate_occurrences.length)}
        </li>
      </ul>
      <p>
        {data.validation.valid ? "قیود سخت برقرارند." : "نقض قیود سخت ثبت شد."}{" "}
        {data.validation.complete ? "پوشش کامل است." : "پوشش کامل نیست."}{" "}
        {data.validation.within_negotiable_budget
          ? "در سقف تعارض‌های مصوب است."
          : "از سقف تعارض‌های مصوب عبور کرده است."}
      </p>
      <Issues
        rows={[
          ...data.validation.hard_violations,
          ...data.validation.negotiable_conflicts,
        ]}
      />
      <details>
        <summary>انتخاب‌های دقیق گروه‌های آموزشی</summary>
        <ul>
          {data.selection_pins.map((row) => (
            <li key={row.department_id}>
              <bdi>{row.department_id}</bdi> · نسخه <bdi>{row.revision_id}</bdi>{" "}
              · {row.reason}
            </li>
          ))}
        </ul>
      </details>
      <Placements rows={data.placements} />
    </section>
  );
}

type Mode = "department" | "global" | "president";

export default function GovernanceWorkspace() {
  const query = new URLSearchParams(location.search);
  const [university, setUniversity] = useState(query.get("university") ?? "");
  const [semester, setSemester] = useState(query.get("semester") ?? "");
  const [round, setRound] = useState(query.get("round") ?? "");
  const [dept, setDept] = useState(query.get("department") ?? "");
  const [snapshot, setSnapshot] = useState("");
  const [mode, setMode] = useState<Mode>("department");
  const [view, setView] = useState<Department>();
  const [composite, setComposite] = useState<Composite>();
  const [inbox, setInbox] = useState<Submission[]>([]);
  const [proposal, setProposal] = useState<Submission>();
  const [choice, setChoice] = useState("");
  const [jobStatus, setJobStatus] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const base = `/api/v1/universities/${encodeURIComponent(university)}/semesters/${encodeURIComponent(semester)}/scheduling`;
  const governance = `${base}/governance`;
  const department = `${governance}/rounds/${encodeURIComponent(round)}/departments/${encodeURIComponent(dept)}`;

  function clearContext() {
    setView(undefined);
    setProposal(undefined);
    setComposite(undefined);
    setInbox([]);
    setChoice("");
  }

  async function run(action: () => Promise<void>) {
    setPending(true);
    setError("");
    setMessage("");
    try {
      await action();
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

  async function post<T>(url: string, value?: object, idempotency?: string) {
    const { csrf_token } = await read<{ csrf_token: string }>(
      await fetch("/api/v1/auth/session"),
    );
    return read<T>(
      await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf_token,
          ...(idempotency ? { "Idempotency-Key": idempotency } : {}),
        },
        body: value ? JSON.stringify(value) : undefined,
      }),
    );
  }

  async function loadDepartment() {
    const data = await read<Department>(
      await fetch(department, { cache: "no-store" }),
    );
    setView(data);
    setChoice(data.selection?.alternative_id ?? "");
  }

  function select(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const picked = view?.alternatives.find((item) => item.id === choice);
    if (!picked || !view) return;
    const values = new FormData(event.currentTarget);
    const reason = String(values.get("reason") ?? "").trim();
    void run(async () => {
      await post(department + "/selections", {
        alternative_id: picked.id,
        revision_id: picked.revision_id,
        expected_version: view.selection?.version ?? 0,
        ...(reason ? { reason } : {}),
      });
      await loadDepartment();
      setMessage("انتخاب گروه ثبت شد.");
    });
  }

  function decision(event: FormEvent<HTMLFormElement>, item: Submission) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const reason = String(data.get("reason") ?? "").trim();
    const action = String(data.get("action") ?? "");
    if (action !== "approve" && !reason) {
      setError("برای رد یا بازنگری، دلیل را وارد کنید.");
      return;
    }
    void run(async () => {
      setProposal(
        await post<Submission>(
          `${governance}/submissions/${item.id}/decision`,
          {
            revision_id: item.revision_id,
            action,
            ...(reason ? { reason } : {}),
          },
        ),
      );
      setMessage("تصمیم روی نسخهٔ نمایش‌داده‌شده ثبت شد.");
    });
  }

  return (
    <main dir="rtl" className="academic-workspace diagnostic-refs">
      <header>
        <h1>انتخاب و بررسی برنامهٔ دانشگاه</h1>
        <a href="/admin">ورود و مدیریت داده‌ها</a>
      </header>
      <section>
        <label>
          شناسهٔ دانشگاه
          <input
            dir="ltr"
            pattern={uuid}
            value={university}
            onChange={(e) => {
              setUniversity(e.target.value);
              clearContext();
            }}
          />
        </label>
        <label>
          شناسهٔ نیم‌سال
          <input
            dir="ltr"
            pattern={uuid}
            value={semester}
            onChange={(e) => {
              setSemester(e.target.value);
              clearContext();
            }}
          />
        </label>
        <label>
          گردش‌کار
          <select
            value={mode}
            onChange={(e) => {
              setMode(e.target.value as Mode);
              clearContext();
            }}
          >
            <option value="department">انتخاب گروه آموزشی</option>
            <option value="global">ترکیب دانشگاه و ارسال</option>
            <option value="president">بررسی ریاست دانشگاه</option>
          </select>
        </label>
        {mode !== "president" && (
          <label>
            شناسهٔ دور یا اجرای حل‌گر
            <input
              dir="ltr"
              pattern={uuid}
              value={round}
              onChange={(e) => {
                setRound(e.target.value);
                clearContext();
              }}
            />
          </label>
        )}
      </section>
      {pending && <p role="status">در حال بررسی</p>}
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {mode === "department" && (
        <section>
          <h2>گزینه‌های گروه آموزشی</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void run(loadDepartment);
            }}
          >
            <label>
              شناسهٔ گروه آموزشی
              <input
                required
                dir="ltr"
                pattern={uuid}
                value={dept}
                onChange={(e) => {
                  setDept(e.target.value);
                  setView(undefined);
                }}
              />
            </label>
            <button disabled={pending}>دریافت گزینه‌ها</button>
          </form>
          {view && (
            <>
              <ul>
                {view.alternatives.map((option) => (
                  <li key={option.id}>
                    <h3>گزینهٔ {numeric.format(option.rank)}</h3>
                    <p>
                      امتیاز تطابق کل دانشگاه{" "}
                      {option.university_match_score == null
                        ? "ناموجود"
                        : numeric.format(Number(option.university_match_score))}
                    </p>
                    <Placements rows={option.placements} />
                    <Issues rows={option.conflicts} />
                    <details>
                      <summary>شواهد گزینه</summary>
                      <p>
                        نسخه <bdi>{option.revision_id}</bdi>
                      </p>
                      <p>
                        حل‌گر <bdi>{option.evidence.native_status}</bdi> · مدل{" "}
                        <bdi>{option.evidence.model_digest}</bdi>
                      </p>
                    </details>
                  </li>
                ))}
              </ul>
              <details>
                <summary>بار تدریس همین گروه</summary>
                <ul>
                  {view.department_workload.map((row) => (
                    <li key={row.instructor_id}>
                      <bdi>{row.instructor_id}</bdi> ·{" "}
                      {numeric.format(Number(row.allocated_credits))} اعتبار بار
                      تدریس
                    </li>
                  ))}
                </ul>
              </details>
              <form onSubmit={select}>
                <label>
                  گزینهٔ منتخب
                  <select
                    required
                    value={choice}
                    onChange={(e) => setChoice(e.target.value)}
                  >
                    <option value="">انتخاب کنید</option>
                    {view.alternatives.map((item) => (
                      <option key={item.id} value={item.id}>
                        گزینهٔ {numeric.format(item.rank)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  دلیل انتخاب
                  <input name="reason" maxLength={1000} />
                </label>
                <button disabled={pending}>ثبت انتخاب گروه</button>
              </form>
              <details>
                <summary>تاریخچهٔ همین گروه</summary>
                <ul>
                  {view.history.map((item) => (
                    <li key={item.version}>
                      انتخاب {numeric.format(item.version)} ·{" "}
                      <bdi>{item.revision_id}</bdi> · {item.reason}
                    </li>
                  ))}
                </ul>
              </details>
            </>
          )}
        </section>
      )}
      {mode === "global" && (
        <>
          <section>
            <h2>ساخت گزینه‌ها و ترکیب</h2>
            <label>
              شناسهٔ نسخهٔ ثابت ورودی برای تولید گزینه‌ها
              <input
                dir="ltr"
                pattern={uuid}
                value={snapshot}
                onChange={(e) => setSnapshot(e.target.value)}
              />
            </label>
            <button
              disabled={pending || !snapshot}
              onClick={() =>
                void run(async () => {
                  const job = await post<{ id: string; state: string }>(
                    `${base}/jobs`,
                    {
                      snapshot_id: snapshot,
                      configuration: { optimization: { alternatives: 3 } },
                    },
                    crypto.randomUUID(),
                  );
                  setRound(job.id);
                  setJobStatus(job.state);
                })
              }
            >
              درخواست تولید گزینه‌های کامل
            </button>{" "}
            <button
              disabled={pending || !round}
              onClick={() =>
                void run(async () => {
                  const job = await read<{ state: string }>(
                    await fetch(`${base}/jobs/${encodeURIComponent(round)}`),
                  );
                  setJobStatus(job.state);
                })
              }
            >
              وضعیت حل‌گر
            </button>
            {jobStatus && <p role="status">{stages[jobStatus]}</p>}
            <button
              disabled={pending || !round}
              onClick={() =>
                void run(async () => {
                  const opened = await post<{ id: string }>(
                    governance + "/rounds",
                    { job_id: round },
                  );
                  setRound(opened.id);
                  setMessage("دور انتخاب گزینه‌ها باز شد.");
                })
              }
            >
              بازکردن دور انتخاب گروه‌ها
            </button>{" "}
            <button
              disabled={pending || !round}
              onClick={() =>
                void run(async () => {
                  setComposite(
                    await post<Composite>(
                      `${governance}/rounds/${encodeURIComponent(round)}/composites`,
                    ),
                  );
                })
              }
            >
              ساخت و اعتبارسنجی ترکیب
            </button>
          </section>
          {composite && (
            <>
              <CompositeDetails data={composite} />
              {composite.revision_id && (
                <a
                  href={`/scheduling/publication?${new URLSearchParams({
                    university,
                    semester,
                    composite: composite.id,
                    revision: composite.revision_id,
                  })}`}
                >
                  ثبت اصلاحیه برای انتشار فعال
                </a>
              )}
              <button
                disabled={
                  pending || !composite.eligible || !composite.revision_id
                }
                onClick={() =>
                  void run(async () => {
                    const submitted = await post<Submission>(
                      governance + "/submissions",
                      {
                        composite_id: composite.id,
                        revision_id: composite.revision_id,
                      },
                    );
                    setMessage(
                      `پیشنهاد برای ریاست دانشگاه ارسال شد. شناسهٔ پیشنهاد ${submitted.id}`,
                    );
                  })
                }
              >
                ارسال به ریاست دانشگاه
              </button>
            </>
          )}
        </>
      )}
      {mode === "president" && (
        <>
          <section>
            <h2>پیشنهادهای ارسالی</h2>
            <button
              disabled={pending}
              onClick={() =>
                void run(async () => {
                  setInbox(
                    await read<Submission[]>(
                      await fetch(governance + "/submissions", {
                        cache: "no-store",
                      }),
                    ),
                  );
                })
              }
            >
              دریافت پیشنهادها
            </button>
            <ul>
              {inbox.map((item) => (
                <li key={item.id}>
                  <button
                    disabled={pending}
                    onClick={() =>
                      void run(async () => {
                        setProposal(
                          await read<Submission>(
                            await fetch(
                              `${governance}/submissions/${item.id}`,
                              { cache: "no-store" },
                            ),
                          ),
                        );
                      })
                    }
                  >
                    بررسی پیشنهاد <bdi>{item.id}</bdi>
                  </button>{" "}
                  · {stages[item.status]}
                </li>
              ))}
            </ul>
          </section>
          {proposal && (
            <>
              {proposal.composite && (
                <CompositeDetails data={proposal.composite} />
              )}
              <section>
                <h2>تصمیم ریاست دانشگاه</h2>
                <p>
                  نسخهٔ مورد بررسی <bdi>{proposal.revision_id}</bdi> ·{" "}
                  {stages[proposal.status]}
                </p>
                <details>
                  <summary>شواهد حل‌گر و امتیاز گزینه‌ها</summary>
                  <p>
                    <code>{JSON.stringify(proposal.alternative_evidence)}</code>
                  </p>
                  <p>
                    <code>{JSON.stringify(proposal.solver_evidence)}</code>
                  </p>
                </details>
                {proposal.decision?.reason && (
                  <p>دلیل تصمیم {proposal.decision.reason}</p>
                )}
                {proposal.amendment && (
                  <details>
                    <summary>اصلاحیهٔ انتشار پیشین</summary>
                    <p>{proposal.amendment.reason}</p>
                    <p>
                      شناسهٔ انتشار{" "}
                      <bdi>{proposal.amendment.publication_id}</bdi>
                    </p>
                    <ul>
                      {proposal.amendment.affected.map(({ occurrence_id }) => (
                        <li key={occurrence_id}>
                          <bdi>{occurrence_id}</bdi>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
                {proposal.status === "submitted" && (
                  <form onSubmit={(e) => decision(e, proposal)}>
                    <div>
                      <label htmlFor="president-action">تصمیم</label>
                      <select id="president-action" name="action">
                        <option value="approve">تأیید</option>
                        <option value="reject">رد</option>
                        <option value="request_revision">
                          درخواست بازنگری
                        </option>
                      </select>
                    </div>
                    <label>
                      دلیل تصمیم
                      <input name="reason" maxLength={1000} />
                    </label>
                    <button disabled={pending}>ثبت تصمیم برای همین نسخه</button>
                  </form>
                )}
              </section>
            </>
          )}
        </>
      )}
    </main>
  );
}

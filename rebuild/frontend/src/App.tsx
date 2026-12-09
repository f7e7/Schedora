import { useEffect, useState } from "react";

import { fetchServiceState, type ServiceState } from "./health";

const messages: Record<ServiceState, string> = {
  checking: "در حال بررسی اتصال",
  ready: "سامانه آماده است",
  degraded: "سامانه هنوز آماده نیست",
  unavailable: "ارتباط با سامانه برقرار نشد",
};

export default function App() {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<ServiceState>("checking");

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => {
      controller.abort();
      setState("unavailable");
    }, 5000);
    void fetchServiceState(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setState(result);
      })
      .catch(() => {
        if (!controller.signal.aborted) setState("unavailable");
      })
      .finally(() => window.clearTimeout(timeout));
    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [attempt]);

  return (
    <main id="main-content" tabIndex={-1}>
      <header>
        <span className="brand" lang="en" dir="ltr">
          Schedora
        </span>
        <h1>سامانه زمان‌بندی دانشگاه</h1>
        <nav aria-label="راهبری اصلی">
          <ul className="navigation">
            <li>
              <a href="/dashboard">داشبورد نقش‌ها</a>
            </li>
            <li>
              <a href="/admin">مدیریت داده‌ها</a>
            </li>
            <li>
              <a href="/scheduling/diagnosis">تشخیص ناممکن‌بودن برنامه</a>
            </li>
            <li>
              <a href="/scheduling/partial-planning">برنامه‌ریزی جزئی</a>
            </li>
            <li>
              <a href="/scheduling/editor">ویرایش برنامهٔ درسی</a>
            </li>
            <li>
              <a href="/scheduling/scenarios">سناریو و ترمیم برنامه</a>
            </li>
            <li>
              <a href="/scheduling/governance">انتخاب و بررسی برنامهٔ دانشگاه</a>
            </li>
            <li>
              <a href="/scheduling/publication">انتشار برنامه و اعلان‌ها</a>
            </li>
            <li>
              <a href="/scheduling/reports">برنامهٔ درسی و گزارش‌ها</a>
            </li>
          </ul>
        </nav>
      </header>
      <section aria-labelledby="status-heading">
        <h2 id="status-heading">وضعیت سامانه</h2>
        <p role="status">{messages[state]}</p>
        <button
          type="button"
          disabled={state === "checking"}
          onClick={() => {
            setState("checking");
            setAttempt(attempt + 1);
          }}
        >
          بررسی دوباره
        </button>
      </section>
    </main>
  );
}

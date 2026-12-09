const locale = "fa-IR-u-ca-persian-nu-arabext";
const gregorianFormat = new Intl.DateTimeFormat("en-US-u-ca-persian-nu-latn", {
  year: "numeric",
  month: "numeric",
  day: "numeric",
  timeZone: "UTC",
});
const DAY = 86_400_000;

export const numbers = new Intl.NumberFormat(locale, {
  maximumFractionDigits: 2,
});
export const number = (value: number) => numbers.format(value);

export function latinDigits(value: string) {
  return value
    .replace(/[۰-۹]/g, (digit) => String(digit.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (digit) => String(digit.charCodeAt(0) - 0x0660));
}

function civilDate(value: string): Date | undefined {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return;
  const date = new Date(`${value}T00:00:00Z`);
  if (
    !Number.isNaN(date.valueOf()) &&
    date.toISOString().slice(0, 10) === value
  )
    return date;
}

function persianParts(value: Date) {
  const parts = gregorianFormat.formatToParts(value);
  return ["year", "month", "day"].map((key) =>
    Number(parts.find((part) => part.type === key)?.value),
  );
}

export function persianInput(value: string) {
  const date = civilDate(value);
  if (!date) return "";
  return persianParts(date)
    .map((part) => number(part).replace("٬", "").padStart(2, "۰"))
    .join("/");
}

export function canonicalDate(value: string): string | undefined {
  const input = latinDigits(value.trim());
  const parts = /^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/.exec(input);
  if (!parts) return;
  const [year, month, day] = parts.slice(1).map(Number);
  if (year < 1 || year > 9377 || month < 1 || month > 12 || day < 1 || day > 31)
    return;
  const target = year * 10000 + month * 100 + day;
  let low = Date.UTC(year + 620, 0, 1) / DAY;
  let high = Date.UTC(year + 623, 0, 1) / DAY;
  while (low <= high) {
    const middle = Math.floor((low + high) / 2);
    const date = new Date(middle * DAY);
    const [y, m, d] = persianParts(date);
    const key = y * 10000 + m * 100 + d;
    if (key === target) return date.toISOString().slice(0, 10);
    if (key < target) low = middle + 1;
    else high = middle - 1;
  }
}

const dates = new Intl.DateTimeFormat(locale, {
  dateStyle: "long",
  timeZone: "UTC",
});
export function academicDate(value: string) {
  const date = civilDate(value);
  return date ? dates.format(date) : "تاریخ نامعتبر";
}

const clocks = new Map<string, Intl.DateTimeFormat>();
export function zoned(instant: string, zone = "UTC", clockOnly = false) {
  const date = new Date(instant);
  if (
    !Number.isFinite(date.valueOf()) ||
    !/(Z|[+-]\d{2}:\d{2})$/i.test(instant)
  ) {
    return "زمان نامعتبر";
  }
  const key = `${zone}/${clockOnly}`;
  let format = clocks.get(key);
  if (!format) {
    try {
      format = new Intl.DateTimeFormat(
        locale,
        clockOnly
          ? {
              timeZone: zone,
              hour: "2-digit",
              minute: "2-digit",
              hourCycle: "h23",
            }
          : {
              timeZone: zone,
              dateStyle: "medium",
              timeStyle: "short",
              hourCycle: "h23",
            },
      );
    } catch {
      return "منطقهٔ زمانی نامعتبر";
    }
    clocks.set(key, format);
  }
  return format.format(date);
}

const offsets = new Map<string, Intl.DateTimeFormat>();
export function utcOffset(instant: string, zone: string) {
  const date = new Date(instant);
  if (!Number.isFinite(date.valueOf())) return "";
  let formatter = offsets.get(zone);
  if (!formatter) {
    try {
      formatter = new Intl.DateTimeFormat("en", {
        timeZone: zone,
        timeZoneName: "longOffset",
      });
    } catch {
      return "";
    }
    offsets.set(zone, formatter);
  }
  return (
    formatter
      .formatToParts(date)
      .find((part) => part.type === "timeZoneName")
      ?.value.replace("GMT", "UTC") ?? ""
  );
}

export function duration(minutes: number) {
  return `${number(minutes)} دقیقه`;
}

export class LocalizedError extends Error {
  constructor(
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

export function publicError(error: unknown) {
  return error instanceof LocalizedError
    ? error.message
    : "ارتباط با سامانه برقرار نشد. دوباره تلاش کنید.";
}

const terms: Record<string, string> = {
  OPTIMAL: "بهینه",
  FEASIBLE: "شدنی",
  INFEASIBLE: "ناممکن",
  PROVEN_INFEASIBLE: "ناممکن با اثبات",
  TIME_LIMIT: "پایان مهلت",
  UNKNOWN: "نامشخص",
  INCONCLUSIVE: "بدون نتیجهٔ قطعی",
  CANCELLED: "لغوشده",
  WORKER_FAILURE: "خطای پردازش",
  INVALID_INPUT: "ورودی نامعتبر",
  MISSING_POLICY: "سیاست لازم یافت نشد",
  MODEL_INVALID: "مدل نامعتبر",
  theory: "نظری",
  practical: "عملی",
  laboratory: "آزمایشگاهی",
  workshop: "کارگاهی",
  hybrid: "ترکیبی",
  course: "درس",
  group: "گروه",
  stored_exact_revision: "ثبت‌شده برای همان نسخه",
  evaluated_exact_revision: "محاسبه‌شده برای همان نسخه",
  scope_limited: "محدود به حوزهٔ دسترسی",
  unavailable: "ناموجود",
};

export function localizedTerm(value: string) {
  return terms[value] ?? "وضعیت دیگر";
}

export function localizeNativeValidation() {
  document.addEventListener(
    "invalid",
    (event) => {
      const control = event.target;
      if (!(
        control instanceof HTMLInputElement ||
        control instanceof HTMLSelectElement ||
        control instanceof HTMLTextAreaElement
      ))
        return;
      const validity = control.validity;
      if (validity.customError) return;
      control.setCustomValidity(
        validity.valueMissing
          ? "این مقدار را وارد کنید."
          : validity.rangeOverflow || validity.rangeUnderflow
            ? "مقدار باید در محدودهٔ مجاز باشد."
            : "قالب مقدار واردشده معتبر نیست.",
      );
    },
    true,
  );
  const clear = (event: Event) => {
    const control = event.target;
    if (
      control instanceof HTMLInputElement ||
      control instanceof HTMLSelectElement ||
      control instanceof HTMLTextAreaElement
    )
      control.setCustomValidity("");
  };
  document.addEventListener("input", clear);
  document.addEventListener("change", clear);
}

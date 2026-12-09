import { canonicalDate, latinDigits, LocalizedError } from "./locale";

export function readUtcInstant(form: FormData, name: string) {
  const day = String(form.get(`${name}_date`) ?? "").trim();
  const clock = latinDigits(String(form.get(`${name}_time`) ?? "").trim());
  if (!day && !clock) return undefined;
  const date = canonicalDate(day);
  const time = /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(clock);
  if (!date || !time)
    throw new LocalizedError("تاریخ شمسی و ساعت معتبر را برای بازه وارد کنید.");
  return `${date}T${time[1].padStart(2, "0")}:${time[2]}:00Z`;
}

export default function PersianInstant({
  name,
  legend,
  required = false,
}: {
  name: string;
  legend: string;
  required?: boolean;
}) {
  return (
    <fieldset className="instant-fields">
      <legend>{legend} به وقت هماهنگ جهانی</legend>
      <label>
        تاریخ شمسی
        <input
          name={`${name}_date`}
          dir="ltr"
          inputMode="text"
          placeholder="۱۴۰۴/۰۱/۰۱"
          required={required}
        />
      </label>
      <label>
        ساعت
        <input
          name={`${name}_time`}
          dir="ltr"
          inputMode="text"
          placeholder="۰۹:۳۰"
          required={required}
        />
      </label>
    </fieldset>
  );
}

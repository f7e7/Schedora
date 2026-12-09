import { describe, expect, it } from "vitest";

import {
  academicDate,
  canonicalDate,
  duration,
  persianInput,
  utcOffset,
  zoned,
} from "./locale";

describe("Persian civil and instant presentation", () => {
  it("round-trips Nowruz, leap Esfand and date-only values", () => {
    expect(persianInput("2025-03-20")).toBe("۱۴۰۳/۱۲/۳۰");
    expect(persianInput("2025-03-21")).toBe("۱۴۰۴/۰۱/۰۱");
    expect(canonicalDate("۱۴۰۳/۱۲/۳۰")).toBe("2025-03-20");
    expect(canonicalDate("١٤٠٤/١/١")).toBe("2025-03-21");
    expect(canonicalDate("۱۴۰۴/۱۲/۳۰")).toBeUndefined();
    expect(academicDate("2025-03-21")).toContain("فروردین");
    expect(academicDate("2025-02-29")).toBe("تاریخ نامعتبر");
  });

  it("uses the supplied campus zone across a DST fold", () => {
    expect(utcOffset("2025-11-02T05:30:00Z", "America/New_York")).toBe(
      "UTC-04:00",
    );
    expect(utcOffset("2025-11-02T06:30:00Z", "America/New_York")).toBe(
      "UTC-05:00",
    );
    expect(zoned("2025-11-02T05:30:00Z", "America/New_York", true)).toBe(
      "۰۱:۳۰",
    );
    expect(zoned("2025-11-02T06:30:00Z", "America/New_York", true)).toBe(
      "۰۱:۳۰",
    );
    expect(zoned("2025-11-02T06:30:00Z", "Asia/Tehran", true)).toBe("۱۰:۰۰");
    expect(zoned("2025-03-09T06:59:00Z", "America/New_York", true)).toBe(
      "۰۱:۵۹",
    );
    expect(zoned("2025-03-09T07:00:00Z", "America/New_York", true)).toBe(
      "۰۳:۰۰",
    );
    expect(zoned("2025-11-02T06:30:00", "Asia/Tehran", true)).toBe(
      "زمان نامعتبر",
    );
    expect(duration(90)).toBe("۹۰ دقیقه");
  });
});

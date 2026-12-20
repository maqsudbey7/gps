import { describe, expect, it } from "vitest";
import { toLiters, validateCal, type CalRow } from "./fuel";

const T: CalRow[] = [[500, 0], [2500, 100], [4500, 200]];

describe("fuel calibration", () => {
  it("interpolates between points", () => {
    expect(toLiters(1500, T)).toBeCloseTo(50);
    expect(toLiters(500, T)).toBe(0);
    expect(toLiters(4500, T)).toBe(200);
  });
  it("never extrapolates beyond 2% tolerance and never converts without a table", () => {
    expect(toLiters(5000, T)).toBeNull();
    expect(toLiters(100, T)).toBeNull();
    expect(toLiters(1500, [])).toBeNull();
    expect(toLiters(null, T)).toBeNull();
  });
  it("validates calibration rows", () => {
    const r = (a: string, b: string) => ({ raw: a, l: b });
    expect(validateCal([], 200)).toBeNull();
    expect(validateCal([r("1", "0")], 200)).toBe("fuel.cal.min_points");
    expect(validateCal([r("1", "0"), r("1", "5")], 200)).toBe("fuel.cal.dup");
    expect(validateCal([r("1", "0"), r("2", "50"), r("3", "10")], 200)).toBe("fuel.cal.mono");
    expect(validateCal([r("1", "0"), r("2", "500")], 200)).toBe("fuel.cal.over");
    expect(validateCal([r("a", "0"), r("2", "5")], 200)).toBe("fuel.cal.nan");
    expect(validateCal([r("1", "-1"), r("2", "5")], 200)).toBe("fuel.cal.neg");
    expect(validateCal([r("500", "0"), r("4500", "200")], 200)).toBeNull();
  });
});

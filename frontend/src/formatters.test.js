import { describe, expect, it } from "vitest";
import { formatApproximateMoney, formatExactMoney } from "./formatters.js";

describe("money presentation", () => {
  it("labels planner amounts as approximate without changing the value", () => {
    expect(formatApproximateMoney(38720)).toBe("Approx. ₹38,720");
  });

  it("keeps user-entered budget values exact and handles missing values", () => {
    expect(formatExactMoney(30000)).toBe("₹30,000");
    expect(formatApproximateMoney(null)).toBe("Not available");
  });
});

import { describe, expect, it } from "vitest";
import { formatDuration, formatViews, slugify, timeAgo } from "./format";

describe("format", () => {
  it("formats views the Polish way", () => {
    expect(formatViews(950)).toBe("950");
    expect(formatViews(48_000)).toBe("48 tys.");
    expect(formatViews(2_300_000)).toBe("2,3 mln");
    expect(formatViews(null)).toBe("—");
  });
  it("formats durations", () => {
    expect(formatDuration(65)).toBe("1:05");
    expect(formatDuration(3725)).toBe("1:02:05");
  });
  it("describes recent times", () => {
    const ago = (ms: number) => new Date(Date.now() - ms).toISOString();
    expect(timeAgo(ago(30_000))).toBe("przed chwilą");
    expect(timeAgo(ago(15 * 60_000))).toBe("15 min temu");
    expect(timeAgo(ago(3 * 86_400_000))).toBe("3 dni temu");
  });
  it("makes safe file names", () => {
    expect(slugify("Jak tworzyć grafikę do druku?")).toBe("jak-tworzyc-grafike-do-druku");
  });
});

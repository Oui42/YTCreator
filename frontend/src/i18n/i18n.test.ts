import { describe, expect, it } from "vitest";
import { t } from "./index";

describe("t()", () => {
  it("returns nested strings", () => {
    expect(t("nav.ideas")).toBe("Pomysły");
  });
  it("fills placeholders", () => {
    expect(t("settings.ollama.running", { version: "1.2" })).toBe("Działa (wersja 1.2)");
  });
  it("returns the key when missing", () => {
    expect(t("nope.missing")).toBe("nope.missing");
    expect(t("nav")).toBe("nav");
  });
});

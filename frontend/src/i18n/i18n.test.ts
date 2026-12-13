import { describe, expect, it } from "vitest";
import en from "./en.json";
import { t } from "./index";
import pl from "./pl.json";

type Dict = { [key: string]: string | Dict };

function flatten(d: Dict, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [k, v] of Object.entries(d)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (typeof v === "string") out.set(key, v);
    else for (const [kk, vv] of flatten(v, key)) out.set(kk, vv);
  }
  return out;
}

const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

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

describe("dictionaries", () => {
  const plKeys = flatten(pl);
  const enKeys = flatten(en);

  it("every language has the same keys", () => {
    expect([...enKeys.keys()].sort()).toEqual([...plKeys.keys()].sort());
  });

  it("translations keep the {placeholders}", () => {
    const wrong = [...plKeys].filter(([k, v]) => enKeys.has(k) && placeholders(v).join() !== placeholders(enKeys.get(k)!).join());
    expect(wrong.map(([k]) => k)).toEqual([]);
  });
});

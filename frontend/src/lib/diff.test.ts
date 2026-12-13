import { describe, expect, it } from "vitest";
import { diffLines, diffStats, diffWords, locate, scriptSections, similarity } from "./diff";

const join = (ops: { type: string; text: string }[], skip: string) =>
  ops
    .filter((o) => o.type !== skip)
    .map((o) => o.text)
    .join("");

describe("diff", () => {
  it("marks changed words and rebuilds both texts", () => {
    const a = "Dziś pokażę, jak zrobić kubek w Blenderze.";
    const b = "Dziś pokażę, jak szybko zrobić kubek w Blenderze 4.";
    const ops = diffWords(a, b);
    expect(join(ops, "add")).toBe(a);
    expect(join(ops, "del")).toBe(b);
    expect(ops.some((o) => o.type === "add" && o.text.includes("szybko"))).toBe(true);
    expect(diffStats(ops)).toEqual({ added: 3, removed: 1 });
  });

  it("groups alternating word changes into phrases", () => {
    const ops = diffWords("Ala ma kota i psa.", "Ola widzi konia i psa.");
    expect(ops).toEqual([
      { type: "del", text: "Ala ma kota" },
      { type: "add", text: "Ola widzi konia" },
      { type: "eq", text: " i psa." },
    ]);
  });

  it("measures how much text survives", () => {
    expect(similarity(diffWords("a b c d", "a b c d"))).toBe(1);
    expect(similarity(diffWords("jeden dwa trzy cztery", "pięć sześć siedem osiem"))).toBe(0);
  });

  it("diffs lines", () => {
    const ops = diffLines("a\nb\nc\n", "a\nB\nc\n");
    expect(ops).toEqual([
      { type: "eq", text: "a\n" },
      { type: "del", text: "b\n" },
      { type: "add", text: "B\n" },
      { type: "eq", text: "c\n" },
    ]);
  });

  it("finds the selection again after the text moved", () => {
    expect(locate("xx abc yy", 3, 6, "abc")).toEqual([3, 6]);
    expect(locate("new xx abc yy", 3, 6, "abc")).toEqual([7, 10]);
    expect(locate("abc abc", 9, 12, "abc")).toBeNull(); // ambiguous
    expect(locate("gone", 0, 3, "abc")).toBeNull();
  });

  it("lists numbered sections only", () => {
    const md = "# Tytuł\n\n## Warianty\nx\n\n## 1. Wstęp _(~40 s)_\nA\n\n## 2. Główna\nB\n\n---\n\n## Źródła\n1. link\n";
    const s = scriptSections(md);
    expect(s.map((x) => x.title)).toEqual(["1. Wstęp", "2. Główna"]);
    expect(md.slice(s[0].from, s[0].to)).toBe("## 1. Wstęp _(~40 s)_\nA");
    expect(md.slice(s[1].from, s[1].to)).toBe("## 2. Główna\nB"); // footer separator excluded
  });
});

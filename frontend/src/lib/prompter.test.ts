import { describe, expect, it } from "vitest";
import { inlinePlain, prompterBlocks, wordCount } from "./prompter";

const md = `# Tytuł

## 1. Wstęp _(~1:10)_

Cześć, to **ważny** film o [Blenderze](https://blender.org) [2].
Druga linia.

> [EKRAN] Logo programu

- pierwszy punkt

## Źródła
1. [Coś](https://x.y)`;

describe("prompter", () => {
  it("strips markup, references and the sources list", () => {
    const blocks = prompterBlocks(md, false);
    expect(blocks).toEqual([
      { kind: "heading", text: "Tytuł" },
      { kind: "heading", text: "1. Wstęp" },
      { kind: "text", text: "Cześć, to ważny film o Blenderze. Druga linia." },
      { kind: "text", text: "• pierwszy punkt" },
    ]);
    expect(wordCount(blocks)).toBe(11);
  });
  it("keeps screen cues when asked", () => {
    expect(prompterBlocks(md, true).some((b) => b.kind === "cue" && b.text === "[EKRAN] Logo programu")).toBe(true);
  });
  it("cleans inline formatting", () => {
    expect(inlinePlain("a *b* __c__ `d`")).toBe("a b c d");
  });

  it("skips title and thumbnail ideas", () => {
    const md = "# Tytuł\n\n## Propozycje tytułu\n- A\n- B\n\n## Pomysły na miniaturę\n- C\n\n## Wstęp\nCześć wszystkim.";
    expect(prompterBlocks(md, false).map((b) => b.text)).toEqual(["Tytuł", "Wstęp", "Cześć wszystkim."]);
  });
});

/** Turns a script's Markdown into what a presenter reads: no markup, no sources, optional screen cues. */

export interface PrompterBlock {
  kind: "heading" | "text" | "cue";
  text: string;
}

const SOURCES = /^#{1,6}\s*(źródła|sources|do weryfikacji)\b/i;
// planning sections of a generated script — not read aloud
const SKIP = /^#{1,6}\s*(propozycje tytułu|pomysły na miniaturę|title ideas|thumbnail ideas)(?![\p{L}])/iu;

export function inlinePlain(text: string): string {
  return text
    .replace(/_\(~?\d+:\d{2}\)_/g, "") // section length marker
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\[(\d+)\]/g, "") // source references
    .replace(/(\*\*|__)(.+?)\1/g, "$2")
    .replace(/([*_])([^*_\s][^*_]*?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s{2,}/g, " ")
    .replace(/\s+([.,!?;:])/g, "$1")
    .trim();
}

export function prompterBlocks(markdown: string, cues: boolean): PrompterBlock[] {
  const out: PrompterBlock[] = [];
  let para: string[] = [];
  let skipping = false;
  const flush = () => {
    if (para.length) out.push({ kind: "text", text: inlinePlain(para.join(" ")) });
    para = [];
  };
  for (const raw of markdown.replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.trim();
    if (SOURCES.test(line)) break; // the sources list is not read aloud
    if (!line || /^(-{3,}|\*{3,})$/.test(line)) {
      flush();
      continue;
    }
    const heading = /^#{1,6}\s+(.*)$/.exec(line);
    if (heading) skipping = SKIP.test(line);
    if (skipping) continue;
    if (heading) {
      flush();
      const text = inlinePlain(heading[1]);
      if (text) out.push({ kind: "heading", text });
      continue;
    }
    if (line.startsWith(">")) {
      flush();
      const text = inlinePlain(line.replace(/^>+\s*/, ""));
      if (cues && text) out.push({ kind: "cue", text });
      continue;
    }
    const item = /^(?:[-*+]|\d+[.)])\s+(.*)$/.exec(line);
    if (item) {
      flush();
      out.push({ kind: "text", text: "• " + inlinePlain(item[1]) });
      continue;
    }
    para.push(line);
  }
  flush();
  return out.filter((b) => b.text);
}

export function wordCount(blocks: PrompterBlock[]): number {
  return blocks
    .filter((b) => b.kind === "text")
    .reduce((n, b) => n + b.text.split(/\s+/).filter(Boolean).length, 0);
}

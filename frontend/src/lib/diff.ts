export type DiffOp = { type: "eq" | "del" | "add"; text: string };

const MAX_CELLS = 6_000_000; // LCS table limit; beyond it the change is shown as one replacement

function merge(ops: DiffOp[]): DiffOp[] {
  const out: DiffOp[] = [];
  for (const op of ops) {
    const last = out[out.length - 1];
    if (last && last.type === op.type) last.text += op.text;
    else if (op.text) out.push({ ...op });
  }
  return out;
}

/** Longest-common-subsequence diff over tokens. */
export function diffTokens(a: string[], b: string[]): DiffOp[] {
  // common prefix/suffix first: edits are usually local
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let endA = a.length;
  let endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA--;
    endB--;
  }
  const head: DiffOp[] = [{ type: "eq", text: a.slice(0, start).join("") }];
  const tail: DiffOp[] = [{ type: "eq", text: a.slice(endA).join("") }];
  const x = a.slice(start, endA);
  const y = b.slice(start, endB);
  const n = x.length;
  const m = y.length;
  if ((n + 1) * (m + 1) > MAX_CELLS) {
    return merge([...head, { type: "del", text: x.join("") }, { type: "add", text: y.join("") }, ...tail]);
  }
  const w = m + 1;
  const table = new Uint32Array((n + 1) * w);
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      table[i * w + j] = x[i] === y[j] ? table[(i + 1) * w + j + 1] + 1 : Math.max(table[(i + 1) * w + j], table[i * w + j + 1]);
    }
  }
  const mid: DiffOp[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (x[i] === y[j]) {
      mid.push({ type: "eq", text: x[i] });
      i++;
      j++;
    } else if (table[(i + 1) * w + j] >= table[i * w + j + 1]) {
      mid.push({ type: "del", text: x[i++] });
    } else {
      mid.push({ type: "add", text: y[j++] });
    }
  }
  while (i < n) mid.push({ type: "del", text: x[i++] });
  while (j < m) mid.push({ type: "add", text: y[j++] });
  return merge([...head, ...mid, ...tail]);
}

/**
 * Make a word diff readable: changes separated only by spaces or a tiny common word become one
 * "old phrase → new phrase" block instead of alternating word shreds.
 */
export function groupChanges(ops: DiffOp[]): DiffOp[] {
  const out: DiffOp[] = [];
  let del = "";
  let add = "";
  const flush = () => {
    if (del) out.push({ type: "del", text: del });
    if (add) out.push({ type: "add", text: add });
    del = add = "";
  };
  ops.forEach((op, k) => {
    if (op.type === "del") del += op.text;
    else if (op.type === "add") add += op.text;
    else {
      const between = (del || add) && k + 1 < ops.length && ops[k + 1].type !== "eq";
      const minor = /^\s*$/.test(op.text) || /^\s*\S{1,3}\s*$/.test(op.text);
      if (between && minor) {
        del += op.text;
        add += op.text;
      } else {
        flush();
        out.push(op);
      }
    }
  });
  flush();
  return merge(out);
}

/** Words with their following whitespace kept, so joining the ops gives back the texts. */
export function diffWords(a: string, b: string): DiffOp[] {
  const split = (s: string) => s.match(/\s+|[^\s]+/g) ?? [];
  return groupChanges(diffTokens(split(a), split(b)));
}

/** Share of the old text's words that survive unchanged (0–1). */
export function similarity(ops: DiffOp[]): number {
  const words = (t: DiffOp["type"]) =>
    ops.filter((o) => o.type === t).reduce((n, o) => n + (o.text.match(/\S+/g)?.length ?? 0), 0);
  const kept = words("eq");
  return kept / Math.max(1, kept + Math.max(words("del"), words("add")));
}

export function diffLines(a: string, b: string): DiffOp[] {
  const split = (s: string) => s.match(/[^\n]*\n|[^\n]+$/g) ?? [];
  return diffTokens(split(a), split(b));
}

export function diffStats(ops: DiffOp[]): { added: number; removed: number } {
  const count = (t: DiffOp["type"]) =>
    ops.filter((o) => o.type === t).reduce((n, o) => n + (o.text.match(/\S+/g)?.length ?? 0), 0);
  return { added: count("add"), removed: count("del") };
}

/** Replace `original` at [from, to) — or, if the text moved meanwhile, at its only other occurrence. */
export function locate(text: string, from: number, to: number, original: string): [number, number] | null {
  if (text.slice(from, to) === original) return [from, to];
  const at = text.indexOf(original);
  if (at === -1 || text.indexOf(original, at + 1) !== -1) return null;
  return [at, at + original.length];
}

/** Script sections: "## 1. Title" headings up to the next level-2 heading. */
export function scriptSections(text: string): { title: string; from: number; to: number }[] {
  const heads = [...text.matchAll(/^## .*$/gm)].map((m) => ({
    title: m[0]
      .slice(3)
      .replace(/\s*_\(~[^)]*\)_\s*$/, "") // "_(~1:10)_" duration marker
      .trim(),
    at: m.index ?? 0,
  }));
  return heads
    .map((h, k) => ({ title: h.title, from: h.at, to: k + 1 < heads.length ? heads[k + 1].at : text.length }))
    .filter((s) => /^\d+\./.test(s.title))
    .map((s) => ({ ...s, to: s.from + text.slice(s.from, s.to).replace(/(\s*\n-{3,})*\s*$/, "").length }));
}

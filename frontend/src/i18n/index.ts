import pl from "./pl.json";

type Dict = { [key: string]: string | Dict };

const dictionaries: Record<string, Dict> = { pl };
let current: Dict = dictionaries.pl;

export function setLanguage(lang: string): void {
  current = dictionaries[lang] ?? dictionaries.pl;
}

/** Translate a dotted key, e.g. t("nav.ideas"), with {name} placeholders. Missing keys return the key. */
export function t(key: string, params?: Record<string, string | number>): string {
  let node: string | Dict | undefined = current;
  for (const part of key.split(".")) {
    if (typeof node !== "object" || node === null) return key;
    node = node[part];
  }
  if (typeof node !== "string") return key;
  if (!params) return node;
  return node.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in params ? String(params[name]) : match,
  );
}

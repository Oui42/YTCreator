import en from "./en.json";
import pl from "./pl.json";

type Dict = { [key: string]: string | Dict };

export const LANGUAGES = [
  { code: "pl", label: "Polski", locale: "pl-PL" },
  { code: "en", label: "English", locale: "en-GB" },
] as const;
export type Language = (typeof LANGUAGES)[number]["code"];

const STORAGE_KEY = "ytc.lang";
const dictionaries: Record<Language, Dict> = { pl, en };
let currentLang: Language = "pl";
let current: Dict = dictionaries.pl;

export function setLanguage(lang: string): void {
  currentLang = lang in dictionaries ? (lang as Language) : "pl";
  current = dictionaries[currentLang];
  document.documentElement.lang = currentLang;
}

export function language(): Language {
  return currentLang;
}

/** BCP 47 locale for dates and numbers in the current language. */
export function locale(): string {
  return LANGUAGES.find((l) => l.code === currentLang)?.locale ?? "pl-PL";
}

/** Language saved by the user (Settings → Aplikacja); Polish by default. */
export function initLanguage(): void {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(STORAGE_KEY);
  } catch {
    // storage unavailable — keep the default
  }
  setLanguage(saved ?? "pl");
}

// Apply the saved language as soon as this module loads: some components build label lists at import time.
if (typeof window !== "undefined") initLanguage();

/** Save and apply; the page reloads so every text is rendered again. */
export function changeLanguage(lang: Language): void {
  localStorage.setItem(STORAGE_KEY, lang);
  window.location.reload();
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

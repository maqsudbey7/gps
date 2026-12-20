import en from "./en.json";
import ru from "./ru.json";
import uz from "./uz.json";

export type Lang = "uz" | "ru" | "en";
export const LANGS: { code: Lang; label: string }[] = [{ code: "uz", label: "O'zbekcha" }, { code: "ru", label: "Русский" }, { code: "en", label: "English" }];

const DICTS: Record<Lang, Record<string, string>> = { uz, ru, en };

export function getLang(): Lang {
  try {
    const v = localStorage.getItem("lang");
    if (v === "uz" || v === "ru" || v === "en") return v;
  } catch { /* localStorage mavjud emas */ }
  return "uz";
}

/** Tilni almashtiradi va sahifani qayta yuklaydi (modul darajasidagi matnlar yangilanishi uchun). */
export function setLang(l: Lang): void {
  try { localStorage.setItem("lang", l); } catch { /* e'tiborsiz */ }
  window.location.reload();
}

/** Tarjima yo'q kalit o'zbekchaga qaytadi (to'liq tarjima bosqichma-bosqich kengaytiriladi). */
export function t(key: string): string {
  return DICTS[getLang()][key] ?? uz[key as keyof typeof uz] ?? key;
}

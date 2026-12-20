import { t } from "../i18n";
const TZ = "Asia/Tashkent";

/** DD.MM.YYYY (Asia/Tashkent) */
export function formatDate(d: Date | string | number): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric",
  }).formatToParts(new Date(d));
  const p = (t: string) => parts.find((x) => x.type === t)!.value;
  return `${p("day")}.${p("month")}.${p("year")}`;
}

export function formatDateTime(d: Date | string | number): string {
  const time = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(d));
  return `${formatDate(d)} ${time}`;
}

/** 3725 -> "1 s 02 daq" */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  if (h > 0) return t("time.hm").replace("{h}", String(h)).replace("{m}", String(m).padStart(2, "0"));
  if (m > 0) return t("time.m").replace("{m}", String(m));
  return t("time.s").replace("{s}", String(s));
}

export function formatTime(d: Date | string | number): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Tashkent", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(d));
}

/** Bugungi sana (Asia/Tashkent), YYYY-MM-DD — <input type="date"> uchun */
export function todayStr(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Tashkent", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}

export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000) + 1;
}

export const addDays = (iso: string, n: number): string => new Date(Date.parse(iso) + n * 86_400_000).toISOString().slice(0, 10);
/** Dushanba (haftaning birinchi kuni) */
export function weekStart(iso: string): string { const wd = (new Date(iso).getUTCDay() + 6) % 7; return addDays(iso, -wd); }
export const hours = (s: number): string => (s / 3600).toFixed(1);

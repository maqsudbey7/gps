import { t } from "../i18n";
export type LiveStatus = "online" | "stale" | "offline";

export interface LiveVehicle {
  vehicle_id: string; plate_number: string; name: string | null; brand: string | null; model: string | null;
  driver_name: string | null; has_device: boolean;
  lat: number | null; lon: number | null; speed_kmh: number | null; heading: number | null; ignition: boolean | null;
  satellites: number | null; gps_time: string | null; seen_at: string | null;
  status: LiveStatus; moving: boolean;
}

export interface Thresholds { online: number; stale: number }
export const MOVING_MIN_SPEED_KMH = 3;
// Qurilma soati biroz oldinda bo'lishi tabiiy (serverdagi CLOCK_SKEW_TOLERANCE bilan bir xil)
const CLOCK_SKEW_MS = 5 * 60_000;

function ageMs(iso: string | null, now: number): number | null {
  return iso ? now - new Date(iso).getTime() : null;
}

function classify(iso: string | null, now: number, t: Thresholds): LiveStatus {
  const age = ageMs(iso, now);
  if (age === null) return "offline";
  if (age < -CLOCK_SKEW_MS) return "stale"; // 5 daqiqadan ko'p oldinda: noto'g'ri soat, ishonmaymiz
  if (age <= t.online * 60_000) return "online";
  if (age <= t.stale * 60_000) return "stale";
  return "offline";
}

/** Server qoidasi bilan bir xil: 'online' faqat aloqa VA koordinata yangi bo'lsa. */
export function liveStatus(v: Pick<LiveVehicle, "seen_at" | "gps_time">, now: number, t: Thresholds): LiveStatus {
  const conn = classify(v.seen_at, now, t);
  if (conn === "online" && classify(v.gps_time, now, t) !== "online") return "stale";
  return conn;
}

export function withStatus(v: LiveVehicle, now: number, t: Thresholds): LiveVehicle {
  const status = liveStatus(v, now, t);
  return { ...v, status, moving: status === "online" && (v.speed_kmh ?? 0) > MOVING_MIN_SPEED_KMH };
}

/** "2 daq oldin" ko'rinishidagi matn */
export function ago(iso: string | null, now: number): string {
  const age = ageMs(iso, now);
  if (age === null) return "—";
  const s = Math.max(0, Math.floor(age / 1000));
  if (s < 60) return t("time.s_ago").replace("{n}", String(s));
  const m = Math.floor(s / 60);
  if (m < 60) return t("time.m_ago").replace("{n}", String(m));
  const h = Math.floor(m / 60);
  if (h < 48) return t("time.h_ago").replace("{n}", String(h));
  return t("time.d_ago").replace("{n}", String(Math.floor(h / 24)));
}

export const STATUS_COLOR: Record<LiveStatus, string> = { online: "#16a34a", stale: "#d97706", offline: "#64748b" };

/** Har transport uchun doimiy rang: xaritadagi iz va ro'yxatdagi belgi bir xil bo'lsin. */
const TRAIL_COLORS = ["#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c", "#0891b2", "#be185d", "#4d7c0f"];
export const trailColor = (id: string): string => TRAIL_COLORS[Math.abs([...id].reduce((h, ch) => (Math.imul(h, 31) + ch.charCodeAt(0)) | 0, 7)) % TRAIL_COLORS.length];

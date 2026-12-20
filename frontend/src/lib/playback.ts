export type RoutePoint = [lat: number, lon: number, time: string, speed: number | null];

export interface Pos { lat: number; lon: number; speed: number | null; time: number; index: number }

/** Uzilish (to'xtash) bu qiymatdan uzun bo'lsa animatsiyada "sakrab" o'tiladi (soniya, haqiqiy vaqt). */
export const SKIP_GAP_S = 120;

export function toMs(points: RoutePoint[]): number[] {
  return points.map((p) => new Date(p[2]).getTime());
}

/** Ikkala chekka nuqta shu tezlikdan (km/soat) sekin bo'lsa segment "turish" hisoblanadi va animatsiyada qisqartiriladi. */
export const STILL_KMH = 1;
const STILL_SEGMENT_S = 0.25;

/**
 * Animatsiya vaqti: har nuqtaning "animatsiya vaqti" (soniya) va jami davomiylik.
 * Uzun uzilishlar (> SKIP_GAP_S) va turgan joydagi segmentlar siqiladi; harakat haqiqiy vaqt nisbatida qoladi.
 */
export function timeline(points: RoutePoint[]): { at: number[]; total: number } {
  const at: number[] = [];
  let acc = 0;
  for (let i = 0; i < points.length; i++) {
    if (i > 0) {
      const dt = Math.max((new Date(points[i][2]).getTime() - new Date(points[i - 1][2]).getTime()) / 1000, 0);
      const a = points[i - 1][3], b = points[i][3];
      const still = a != null && b != null && a <= STILL_KMH && b <= STILL_KMH;
      acc += dt > SKIP_GAP_S ? 1 : still ? Math.min(dt, STILL_SEGMENT_S) : dt;
    }
    at.push(acc);
  }
  return { at, total: acc };
}

/** `elapsed` paytidagi joylashuv: qo'shni nuqtalar orasida chiziqli interpolatsiya. */
export function positionAt(points: RoutePoint[], at: number[], elapsed: number): Pos | null {
  const n = points.length;
  if (n === 0) return null;
  if (elapsed <= 0 || n === 1) return { lat: points[0][0], lon: points[0][1], speed: points[0][3], time: new Date(points[0][2]).getTime(), index: 0 };
  if (elapsed >= at[n - 1]) {
    const p = points[n - 1];
    return { lat: p[0], lon: p[1], speed: p[3], time: new Date(p[2]).getTime(), index: n - 1 };
  }
  let lo = 0, hi = n - 1; // at[lo] <= elapsed < at[hi]
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (at[mid] <= elapsed) lo = mid; else hi = mid;
  }
  const span = at[hi] - at[lo];
  const f = span > 0 ? (elapsed - at[lo]) / span : 0;
  const a = points[lo], b = points[hi];
  const ta = new Date(a[2]).getTime(), tb = new Date(b[2]).getTime();
  return { lat: a[0] + (b[0] - a[0]) * f, lon: a[1] + (b[1] - a[1]) * f, speed: a[3], time: ta + (tb - ta) * f, index: lo };
}

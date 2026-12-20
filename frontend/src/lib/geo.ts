import L from "leaflet";
import type { Geofence } from "./types";

/** Geozona chegara nuqtalari (xaritaga qo'shilmasdan ham ishlaydi; L.circle().getBounds() xaritasiz ishlamaydi). */
export function fenceBounds(f: Pick<Geofence, "shape" | "center_lat" | "center_lon" | "radius_m" | "polygon">): L.LatLngBounds | null {
  if (f.shape === "circle") {
    if (f.center_lat == null || f.center_lon == null || !f.radius_m) return null;
    return L.latLng(f.center_lat, f.center_lon).toBounds(f.radius_m * 2);
  }
  if (!f.polygon || f.polygon.length === 0) return null;
  return L.latLngBounds(f.polygon as L.LatLngTuple[]);
}

/** To'g'ri chiziq masofasi (km), haversine. Yo'l masofasi emas. */
export function haversineKm(a: [number, number], b: [number, number]): number {
  const R = 6371, rad = Math.PI / 180;
  const dLat = (b[0] - a[0]) * rad, dLon = (b[1] - a[1]) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/** Geozona markazi: aylana uchun markaz, ko'pburchak uchun cho'qqilar o'rtachasi. */
export function fenceCenter(f: Pick<Geofence, "center_lat" | "center_lon" | "polygon">): [number, number] | null {
  if (f.center_lat != null && f.center_lon != null) return [f.center_lat, f.center_lon];
  if (f.polygon && f.polygon.length) return [f.polygon.reduce((s, p) => s + p[0], 0) / f.polygon.length, f.polygon.reduce((s, p) => s + p[1], 0) / f.polygon.length];
  return null;
}

/** Real yo'l to'g'ri chiziqdan uzunroq; taxminiy koeffitsient (marshrut xizmati ulanmagan). */
export const ROAD_FACTOR = 1.3;

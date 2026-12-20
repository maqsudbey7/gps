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

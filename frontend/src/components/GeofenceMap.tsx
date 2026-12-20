import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";
import { fenceBounds } from "../lib/geo";
import type { Geofence } from "../lib/types";

export interface Draft {
  shape: "circle" | "polygon";
  center: [number, number] | null;
  radius: number;
  polygon: [number, number][];
}

interface Props {
  fences: Geofence[];
  selectedId: string | null;
  draft: Draft | null;                    // tahrirlanayotgan shakl (null = ko'rish rejimi)
  onMapClick: (lat: number, lon: number) => void;
  onSelect: (id: string) => void;
}

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

function textNode(s: string): HTMLElement {
  const el = document.createElement("span");
  el.textContent = s;                     // foydalanuvchi matni HTML sifatida emas, matn sifatida
  return el;
}

export default function GeofenceMap({ fences, selectedId, draft, onMapClick, onSelect }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const shapes = useRef<L.LayerGroup | null>(null);
  const edit = useRef<L.LayerGroup | null>(null);
  const clickRef = useRef(onMapClick);
  clickRef.current = onMapClick;
  const fitted = useRef(false);

  useEffect(() => {
    const m = L.map(el.current!, { center: [41.3, 64.5], zoom: 6 });
    L.tileLayer(TILES, { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(m);
    shapes.current = L.layerGroup().addTo(m);
    edit.current = L.layerGroup().addTo(m);
    m.on("click", (e: L.LeafletMouseEvent) => clickRef.current(e.latlng.lat, e.latlng.lng));
    map.current = m;
    return () => { m.remove(); map.current = null; fitted.current = false; };
  }, []);

  useEffect(() => {
    const g = shapes.current, m = map.current;
    if (!g || !m) return;
    g.clearLayers();
    const bounds: L.LatLngBounds[] = [];
    for (const f of fences) {
      const sel = f.id === selectedId;
      const style = { color: sel ? "#1d4ed8" : f.active ? "#0891b2" : "#94a3b8", weight: sel ? 3 : 2, fillOpacity: sel ? 0.25 : 0.12 };
      let layer: L.Path | null = null;
      if (f.shape === "circle" && f.center_lat != null && f.center_lon != null && f.radius_m) {
        layer = L.circle([f.center_lat, f.center_lon], { radius: f.radius_m, ...style });
      } else if (f.polygon) {
        layer = L.polygon(f.polygon as L.LatLngTuple[], style);
      }
      const fb = fenceBounds(f);
      if (fb) bounds.push(fb);
      if (layer) {
        layer.bindTooltip(textNode(f.name), { sticky: true });
        layer.on("click", (ev) => { L.DomEvent.stopPropagation(ev as unknown as Event); onSelect(f.id); });
        layer.addTo(g);
      }
    }
    if (!fitted.current && bounds.length && !draft) {
      fitted.current = true;
      m.fitBounds(bounds.reduce((acc, x) => acc.extend(x)), { padding: [40, 40], maxZoom: 15 });
    }
  }, [fences, selectedId, onSelect, draft]);

  useEffect(() => {
    const g = edit.current;
    if (!g) return;
    g.clearLayers();
    if (!draft) return;
    const style = { color: "#dc2626", weight: 3, dashArray: "6 4", fillOpacity: 0.15 };
    if (draft.shape === "circle" && draft.center) {
      L.circle(draft.center, { radius: Math.max(draft.radius, 1), ...style }).addTo(g);
      L.circleMarker(draft.center, { radius: 5, color: "#dc2626" }).addTo(g);
    } else if (draft.shape === "polygon") {
      if (draft.polygon.length >= 3) L.polygon(draft.polygon as L.LatLngTuple[], style).addTo(g);
      else if (draft.polygon.length === 2) L.polyline(draft.polygon as L.LatLngTuple[], style).addTo(g);
      draft.polygon.forEach((p) => L.circleMarker(p as L.LatLngTuple, { radius: 5, color: "#dc2626", fillOpacity: 1 }).addTo(g));
    }
  }, [draft]);

  return <div ref={el} className="h-full w-full cursor-crosshair" data-testid="geofence-map" />;
}

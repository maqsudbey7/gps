import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";
import type { StopRec } from "../lib/types";

interface Props {
  points: [number, number, string, number | null][];
  stops: StopRec[];
  highlight: { from: number; to: number } | null;   // tanlangan safar vaqt oralig'i (ms)
  marker: { lat: number; lon: number } | null;      // animatsiya markeri
}

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

const dot = (color: string, size = 14) =>
  L.divIcon({ className: "", iconSize: [size, size], iconAnchor: [size / 2, size / 2],
    html: `<div style="width:${size}px;height:${size}px;border-radius:50%;background:${color};border:2px solid #fff;box-shadow:0 0 2px #0006"></div>` });

function textNode(s: string): HTMLElement {
  const el = document.createElement("span"); // matn sifatida (HTML emas)
  el.textContent = s;
  return el;
}

export default function RouteMap({ points, stops, highlight, marker }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const hl = useRef<L.Polyline | null>(null);
  const mk = useRef<L.Marker | null>(null);

  useEffect(() => {
    const m = L.map(el.current!, { center: [41.3, 64.5], zoom: 6 });
    L.tileLayer(TILES, { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    return () => { m.remove(); map.current = null; layer.current = null; hl.current = null; mk.current = null; };
  }, []);

  useEffect(() => {
    const g = layer.current, m = map.current;
    if (!g || !m) return;
    g.clearLayers();
    hl.current = null;
    if (points.length === 0) return;
    const ll = points.map((p) => [p[0], p[1]] as L.LatLngTuple);
    L.polyline(ll, { color: "#2563eb", weight: 4, opacity: 0.75 }).addTo(g);
    L.marker(ll[0], { icon: dot("#16a34a", 18), title: "Boshlanish" }).addTo(g);
    L.marker(ll[ll.length - 1], { icon: dot("#dc2626", 18), title: "Tugash" }).addTo(g);
    for (const s of stops) {
      const dur = Math.round(s.duration_s / 60);
      L.marker([s.lat, s.lon], { icon: dot("#d97706", 12) }).bindTooltip(textNode(`${dur} daq`)).addTo(g);
    }
    m.fitBounds(L.latLngBounds(ll), { padding: [40, 40], maxZoom: 16 });
  }, [points, stops]);

  useEffect(() => {
    const g = layer.current;
    if (!g) return;
    if (hl.current) { g.removeLayer(hl.current); hl.current = null; }
    if (!highlight || points.length === 0) return;
    const seg = points.filter((p) => { const t = new Date(p[2]).getTime(); return t >= highlight.from && t <= highlight.to; })
      .map((p) => [p[0], p[1]] as L.LatLngTuple);
    if (seg.length > 1) {
      hl.current = L.polyline(seg, { color: "#f97316", weight: 6 }).addTo(g);
      map.current?.fitBounds(L.latLngBounds(seg), { padding: [50, 50], maxZoom: 16 });
    }
  }, [highlight, points]);

  useEffect(() => {
    const m = map.current;
    if (!m) return;
    if (!marker) { mk.current?.remove(); mk.current = null; return; }
    if (!mk.current) mk.current = L.marker([marker.lat, marker.lon], { icon: dot("#7c3aed", 20), zIndexOffset: 1000 }).addTo(m);
    else mk.current.setLatLng([marker.lat, marker.lon]);
  }, [marker]);

  return <div ref={el} className="h-full w-full" data-testid="route-map" />;
}

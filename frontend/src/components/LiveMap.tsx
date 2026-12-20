import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster";
import "leaflet.markercluster/dist/MarkerCluster.css";
import "leaflet.markercluster/dist/MarkerCluster.Default.css";
import { useEffect, useRef } from "react";
import { api } from "../api/client";
import { todayStr } from "../lib/format";
import { haversineKm } from "../lib/geo";
import { type LiveVehicle, STATUS_COLOR, trailColor as colorFor } from "../lib/live";

/** Toshkent kuni chegarasidagi nuqtalar tushib qolmasligi uchun kecha + bugun so'raladi; aniq davr `after` bilan cheklanadi. */
const dayBefore = () => new Date(new Date(`${todayStr()}T00:00:00Z`).getTime() - 86_400_000).toISOString().slice(0, 10);
const TRAIL_MAX = 3000;         // bir transport uchun xotiradagi eng ko'p nuqta (~25 km 25 m qadam bilan)
const TRAIL_MINUTES = 180;      // dastlab bazadan yuklanadigan oxirgi davr
const FADE_STEPS = 24;          // tanlangan transport izi shuncha bo'lakka bo'linib, eskisi so'nib boradi
const OTHER_TRAIL_KM = 1;       // tanlanmagan transportlar uchun qisqa xira iz

interface Props {
  vehicles: LiveVehicle[];
  selectedId: string | null;
  followIds: Set<string>;
  onSelect: (id: string) => void;
  trailKm?: number;
}

// OpenStreetMap standart tile serveri: katta yuklamada o'z tile serveri yoki pullik xizmat kerak (buyurtmachi qarori).
const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const UZ_CENTER: L.LatLngTuple = [41.3, 64.5];

function icon(v: LiveVehicle, selected: boolean): L.DivIcon {
  const color = STATUS_COLOR[v.status];
  const ring = selected ? "box-shadow:0 0 0 3px #1d4ed8;" : "";
  // Yo'nalish strelkasi faqat harakatda; to'xtagan/offline transport oddiy nuqta
  const inner = v.moving && v.heading != null
    ? `<div style="transform:rotate(${v.heading}deg);width:0;height:0;border-left:7px solid transparent;border-right:7px solid transparent;border-bottom:16px solid #fff;margin-top:-2px"></div>`
    : "";
  return L.divIcon({
    className: "",
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    html: `<div style="width:26px;height:26px;border-radius:50%;background:${color};border:2px solid #fff;${ring}display:flex;align-items:center;justify-content:center;opacity:${v.status === "offline" ? 0.7 : 1}">${inner}</div>`,
  });
}

function tooltipNode(v: LiveVehicle): HTMLElement {
  const el = document.createElement("span"); // textContent: foydalanuvchi matni HTML sifatida talqin qilinmaydi
  el.textContent = v.name ? `${v.plate_number} · ${v.name}` : v.plate_number;
  return el;
}

export default function LiveMap({ vehicles, selectedId, followIds, onSelect, trailKm = 5 }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const cluster = useRef<L.MarkerClusterGroup | null>(null);
  const markers = useRef<Map<string, L.Marker>>(new Map());
  const fitted = useRef(false);
  const trails = useRef<Map<string, L.LatLngTuple[]>>(new Map());
  const lines = useRef<Map<string, L.LayerGroup>>(new Map());
  const seeded = useRef<Set<string>>(new Set());
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    const m = L.map(el.current!, { center: UZ_CENTER, zoom: 6, zoomControl: true });
    L.tileLayer(TILES, { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(m);
    const c = L.markerClusterGroup({ showCoverageOnHover: false, maxClusterRadius: 50 });
    m.addLayer(c);
    map.current = m;
    cluster.current = c;
    return () => {
      m.remove(); map.current = null; cluster.current = null; markers.current.clear(); fitted.current = false;
      trails.current.clear(); lines.current.clear(); seeded.current.clear();
    };
  }, []);

  /** Oxirgi `km` kilometrlik qism (oxiridan boshlab masofa yig'iladi). */
  const tail = (pts: L.LatLngTuple[], km: number): L.LatLngTuple[] => {
    let acc = 0, k = pts.length - 1;
    while (k > 0 && acc < km) { acc += haversineKm([pts[k][0], pts[k][1]], [pts[k - 1][0], pts[k - 1][1]]); k -= 1; }
    return pts.slice(k);
  };

  const drawTrail = (id: string, selected: boolean) => {
    const m = map.current, all = trails.current.get(id);
    lines.current.get(id)?.remove();
    lines.current.delete(id);
    if (!m || !all || all.length < 2) return;
    const color = colorFor(id);
    const g = L.layerGroup();
    const opts = { lineCap: "round", lineJoin: "round", interactive: false } as const;
    if (!selected) {
      const pts = tail(all, OTHER_TRAIL_KM);
      L.polyline(pts, { color: "#ffffff", weight: 7, opacity: 0.5, ...opts }).addTo(g);
      L.polyline(pts, { color, weight: 4, opacity: 0.6, ...opts }).addTo(g);
    } else {
      // Tanlangan transport: tanlangan km gacha iz, eskirgan qismi asta-sekin shaffoflashib yo'qoladi
      const pts = tail(all, trailKm);
      const n = Math.max(1, Math.min(FADE_STEPS, pts.length - 1));
      const per = (pts.length - 1) / n;
      for (let i = 0; i < n; i++) {
        const seg = pts.slice(Math.floor(i * per), Math.min(pts.length, Math.floor((i + 1) * per) + 1));
        if (seg.length < 2) continue;
        const a = (i + 1) / n;                        // 0..1: eng eskisi ~0, eng yangisi 1
        const fade = 0.05 + 0.95 * a * a;
        L.polyline(seg, { color: "#ffffff", weight: 10, opacity: 0.9 * fade, ...opts }).addTo(g);
        L.polyline(seg, { color, weight: 6, opacity: fade, ...opts }).addTo(g);
      }
    }
    g.addTo(m);
    lines.current.set(id, g);
  };

  // Tanlov yoki iz uzunligi o'zgarganda barcha izlar qayta chiziladi
  useEffect(() => { for (const id of trails.current.keys()) drawTrail(id, id === selectedId); }, [selectedId, trailKm]); // eslint-disable-line react-hooks/exhaustive-deps

  // Har transportning oxirgi 30 daqiqalik yo'lini bir marta bazadan yuklaymiz; keyin jonli nuqtalar qo'shiladi
  useEffect(() => {
    const since = new Date(Date.now() - TRAIL_MINUTES * 60_000).toISOString();
    for (const v of vehicles) {
      if (v.lat == null || !v.has_device || seeded.current.has(v.vehicle_id)) continue;
      seeded.current.add(v.vehicle_id);
      api<{ items: { lat: number; lon: number }[] }>(`/vehicles/${v.vehicle_id}/points?after=${encodeURIComponent(since)}&date_from=${dayBefore()}&date_to=${todayStr()}&limit=${TRAIL_MAX}`)
        .then((r) => {
          const hist = r.items.map((p) => [p.lat, p.lon] as L.LatLngTuple);
          const cur = trails.current.get(v.vehicle_id) ?? [];
          trails.current.set(v.vehicle_id, [...hist, ...cur].slice(-TRAIL_MAX));
          drawTrail(v.vehicle_id, v.vehicle_id === selectedId);
        })
        .catch(() => { seeded.current.delete(v.vehicle_id); });   // ruxsat yo'q yoki tarmoq xatosi: keyingi yangilanishda qayta uriniladi
    }
  }, [vehicles]); // eslint-disable-line react-hooks/exhaustive-deps

  // Markerlarni yangilash
  useEffect(() => {
    const c = cluster.current;
    if (!c) return;
    const seen = new Set<string>();
    for (const v of vehicles) {
      if (v.lat == null || v.lon == null) continue;
      seen.add(v.vehicle_id);
      const ic = icon(v, v.vehicle_id === selectedId);
      const tr = trails.current.get(v.vehicle_id) ?? [];
      const last = tr[tr.length - 1];
      if (!last || last[0] !== v.lat || last[1] !== v.lon) {
        tr.push([v.lat, v.lon]);
        if (tr.length > TRAIL_MAX) tr.shift();
        trails.current.set(v.vehicle_id, tr);
        drawTrail(v.vehicle_id, v.vehicle_id === selectedId);
      }
      let mk = markers.current.get(v.vehicle_id);
      if (!mk) {
        mk = L.marker([v.lat, v.lon], { icon: ic, title: v.plate_number });
        mk.bindTooltip(tooltipNode(v), { direction: "top", offset: [0, -12] });
        mk.on("click", () => onSelectRef.current(v.vehicle_id));
        markers.current.set(v.vehicle_id, mk);
        c.addLayer(mk);
      } else {
        mk.setLatLng([v.lat, v.lon]);
        mk.setIcon(ic);
        mk.setTooltipContent(tooltipNode(v));
      }
    }
    for (const [id, mk] of markers.current) {
      if (!seen.has(id)) { c.removeLayer(mk); markers.current.delete(id); }
    }
    // Birinchi marta koordinatali transport paydo bo'lganda hammasini ko'rsatamiz
    if (!fitted.current && markers.current.size > 0 && map.current) {
      fitted.current = true;
      map.current.fitBounds(L.latLngBounds([...markers.current.values()].map((x) => x.getLatLng())), { maxZoom: 14, padding: [40, 40] });
    }
  }, [vehicles, selectedId]);

  // Tanlangan transportga o'tish (kuzatilayotganlar bo'lmasa)
  useEffect(() => {
    if (!selectedId || followIds.size > 0 || !map.current) return;
    const mk = markers.current.get(selectedId);
    if (mk) map.current.setView(mk.getLatLng(), Math.max(map.current.getZoom(), 14), { animate: true });
  }, [selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Bir nechta transportni kuzatish: ularning hammasi ko'rinadigan qilib moslashtiriladi
  useEffect(() => {
    if (followIds.size === 0 || !map.current) return;
    const pts = [...followIds].map((id) => markers.current.get(id)?.getLatLng()).filter((p): p is L.LatLng => !!p);
    if (pts.length) map.current.fitBounds(L.latLngBounds(pts), { maxZoom: 16, padding: [60, 60], animate: true });
  }, [vehicles, followIds]);

  return <div ref={el} className="h-full w-full" data-testid="live-map" />;
}

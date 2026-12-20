import { useCallback, useEffect, useRef, useState } from "react";
import { api, refreshOnce, tokens } from "../api/client";
import { type LiveVehicle, type Thresholds, withStatus } from "./live";

export type ConnState = "connecting" | "live" | "reconnecting" | "error";

interface Snapshot { server_time: string; online_max_minutes: number; stale_max_minutes: number; vehicles: LiveVehicle[] }

export function wsUrl(): string {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/api/v1/ws/live`;
}

/**
 * Jonli oqim: WebSocket (token birinchi xabarda, URL'da emas), uzilsa eksponensial kechikish bilan qayta ulanadi,
 * 4401 (token/sessiya) bo'lsa avval refresh qiladi. Holat (online/stale/offline) har 15 soniyada vaqt bo'yicha qayta hisoblanadi.
 */
export function useLiveFeed() {
  const [raw, setRaw] = useState<Record<string, LiveVehicle>>({});
  const [conn, setConn] = useState<ConnState>("connecting");
  const [thr, setThr] = useState<Thresholds>({ online: 5, stale: 30 });
  const [now, setNow] = useState(() => Date.now());
  const offset = useRef(0); // server vaqti - mahalliy vaqt
  const refetching = useRef(false);

  const loadSnapshot = useCallback(async () => {
    if (refetching.current) return;
    refetching.current = true;
    try {
      const s = await api<Snapshot>("/live/vehicles");
      offset.current = new Date(s.server_time).getTime() - Date.now();
      setThr({ online: s.online_max_minutes, stale: s.stale_max_minutes });
      setRaw(Object.fromEntries(s.vehicles.map((v) => [v.vehicle_id, v])));
    } finally { refetching.current = false; }
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // Ko'p xabar kelganda sahifa qotmasligi uchun pozitsiyalar yig'ilib, 250 ms da bir marta qo'llanadi (har transport uchun eng yangisi)
    const pending = new Map<string, Record<string, any>>();
    let flushTimer: ReturnType<typeof setTimeout> | undefined;
    const flush = () => {
      flushTimer = undefined;
      if (pending.size === 0) return;
      const batch = [...pending.values()];
      pending.clear();
      setRaw((cur) => {
        let next = cur, unknown = false;
        for (const m of batch) {
          const v = next[m.vehicle_id];
          if (!v) { unknown = true; continue; }
          if (v.gps_time && new Date(m.gps_time) <= new Date(v.gps_time)) continue; // eski/takror
          if (next === cur) next = { ...cur };
          next[m.vehicle_id] = { ...v, lat: m.lat, lon: m.lon, speed_kmh: m.speed_kmh, heading: m.heading,
            ignition: m.ignition, satellites: m.satellites ?? v.satellites, gps_time: m.gps_time, seen_at: m.seen_at ?? m.gps_time };
        }
        if (unknown) loadSnapshot().catch(() => {}); // yangi biriktirilgan transport
        return next;
      });
    };

    const schedule = () => {
      attempt += 1;
      setConn("reconnecting");
      timer = setTimeout(connect, Math.min(30_000, 500 * 2 ** attempt));
    };

    const connect = () => {
      if (stopped) return;
      ws = new WebSocket(wsUrl());
      ws.onopen = () => ws!.send(JSON.stringify({ type: "auth", token: tokens.access() }));
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);
        if (m.type === "hello") {
          offset.current = new Date(m.server_time).getTime() - Date.now();
          setThr({ online: m.online_max_minutes, stale: m.stale_max_minutes });
        } else if (m.type === "snapshot") {
          attempt = 0;
          setRaw(Object.fromEntries((m.vehicles as LiveVehicle[]).map((v) => [v.vehicle_id, v])));
          setConn("live");
        } else if (m.type === "position") {
          const prev = pending.get(m.vehicle_id);
          if (!prev || new Date(m.gps_time) > new Date(prev.gps_time)) pending.set(m.vehicle_id, m);
          if (!flushTimer) flushTimer = setTimeout(flush, 250);
        }
      };
      ws.onclose = async (e) => {
        if (stopped) return;
        if (e.code === 4401 && !(await refreshOnce())) { setConn("error"); return; }
        if (e.code === 4403) { setConn("error"); return; }
        schedule();
      };
    };

    connect();
    const tick = setInterval(() => setNow(Date.now()), 15_000);
    return () => { stopped = true; clearTimeout(timer); clearTimeout(flushTimer); clearInterval(tick); ws?.close(); };
  }, [loadSnapshot]);

  const serverNow = now + offset.current;
  const vehicles = Object.values(raw).map((v) => withStatus(v, serverNow, thr));
  return { vehicles, conn, now: serverNow };
}

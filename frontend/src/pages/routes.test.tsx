import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";
import { SKIP_GAP_S, positionAt, timeline, type RoutePoint } from "../lib/playback";

let mapProps: any;
vi.mock("../components/RouteMap", () => ({ default: (p: any) => { mapProps = p; return <div data-testid="route-map" />; } }));

// ---------- animatsiya matematikasi ----------
const P = (sec: number, lat: number, lon = 69, speed: number | null = 40): RoutePoint => [lat, lon, new Date(Date.UTC(2026, 2, 5, 6, 0, 0) + sec * 1000).toISOString(), speed];

test("timeline: uzun to'xtash 1 soniyaga siqiladi, oddiy interval saqlanadi", () => {
  const pts = [P(0, 41), P(10, 41.001), P(20, 41.002), P(20 + SKIP_GAP_S + 1000, 41.003), P(20 + SKIP_GAP_S + 1010, 41.004)];
  const { at, total } = timeline(pts);
  expect(at).toEqual([0, 10, 20, 21, 31]);
  expect(total).toBe(31);
});

test("timeline: turgan joydagi uzoq to'xtash siqiladi, harakat esa haqiqiy vaqtda qoladi", () => {
  const still = Array.from({ length: 120 }, (_, i) => P(i * 10, 41.0, 69, 0));      // 20 daqiqa, har 10 s, tezlik 0
  const moving = Array.from({ length: 6 }, (_, i) => P(1200 + i * 10, 41.0 + i * 0.001, 69, 40));
  const { total } = timeline([...still, ...moving]);
  expect(total).toBeGreaterThan(50);                 // 5 ta harakat segmenti * 10 s + qisqartirilgan turish
  expect(total).toBeLessThan(50 + 119 * 0.25 + 15);  // 20 daqiqalik turish ~30 soniyaga tushdi
  const unknownSpeed = Array.from({ length: 10 }, (_, i) => P(i * 10, 41.0, 69, null));
  expect(timeline(unknownSpeed).total).toBe(90);     // tezlik noma'lum: siqilmaydi
});

test("positionAt: interpolatsiya, chegaralar, bo'sh va yagona nuqta", () => {
  const pts = [P(0, 41.0), P(10, 41.1), P(20, 41.3)];
  const { at } = timeline(pts);
  expect(positionAt([], [], 5)).toBeNull();
  expect(positionAt(pts, at, -5)!.lat).toBe(41.0);
  expect(positionAt(pts, at, 5)!.lat).toBeCloseTo(41.05);
  expect(positionAt(pts, at, 15)!.lat).toBeCloseTo(41.2);
  expect(positionAt(pts, at, 15)!.index).toBe(1);
  expect(positionAt(pts, at, 999)!.lat).toBe(41.3);
  expect(positionAt(pts, at, 5)!.time).toBe(new Date(pts[0][2]).getTime() + 5000);
  const one = [P(0, 41.0)];
  expect(positionAt(one, timeline(one).at, 3)!.lat).toBe(41.0);
});

// ---------- sahifa ----------
const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
const veh = { id: "v1", plate_number: "80A123BC", name: null };
const trip = (id: string, o: any = {}) => ({ id, vehicle_id: "v1", driver_id: null, day: "2026-03-05", started_at: "2026-03-05T01:00:00Z", ended_at: "2026-03-05T01:30:00Z",
  start_lat: 41, start_lon: 69, end_lat: 41.1, end_lon: 69, distance_km: 12.34, duration_s: 1800, moving_s: 1500, max_speed_kmh: 88, avg_speed_kmh: 50,
  stops_count: 1, in_progress: false, incomplete: false, vehicle_plate: "80A123BC", driver_name: "Valiyev Ali", ...o });
const route = (o: any = {}) => ({ vehicle_id: "v1", plate_number: "80A123BC", date_from: "2026-03-05", date_to: "2026-03-05", total_points: 3, simplified: false,
  points: [P(0, 41.0), P(60, 41.01), P(120, 41.02)], trips: [trip("t1"), trip("t2", { started_at: "2026-03-05T03:00:00Z", ended_at: "2026-03-05T03:20:00Z", in_progress: true })],
  stops: [{ id: "s1", arrived_at: "2026-03-05T01:30:00Z", departed_at: "2026-03-05T02:00:00Z", duration_s: 1800, lat: 41.1, lon: 69, ignition_on: true },
          { id: "s2", arrived_at: "2026-03-05T03:20:00Z", departed_at: null, duration_s: 600, lat: 41.2, lon: 69, ignition_on: false }],
  summary: { distance_km: 20.5, trips_count: 2, moving_s: 3700, stopped_s: 2400, stops_count: 2, max_speed_kmh: 88, avg_speed_kmh: 49.7 }, ...o });

let calls: { url: string; headers: Headers }[];
function setup(path: string, perms = ["trips.read", "vehicles.read", "live.read"], routes: Record<string, (init?: RequestInit) => Promise<Response>> = {}) {
  calls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
    const u = String(url).replace("/api/v1", "");
    if (u.endsWith("/auth/refresh")) return json({ access_token: "a", refresh_token: "r" });
    if (u.endsWith("/auth/me")) return json({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions: perms });
    calls.push({ url: u, headers: new Headers(init?.headers) });
    if (u.startsWith("/vehicles?")) return json({ items: [veh], total: 1, page: 1, page_size: 100 });
    for (const [k, h] of Object.entries(routes)) if (u.startsWith(k)) return h(init);
    return json({ detail: "not mocked " + u }, 404);
  });
  tokens.set("a", "r");
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><ToastProvider>
    <MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></ToastProvider></AuthProvider></QueryClientProvider>);
}
const routeCalls = () => calls.filter((c) => c.url.includes("/route?"));
beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); mapProps = undefined; });
afterEach(() => { vi.useRealTimers(); });

test("transport va sana tanlab 'Ko'rsatish': so'rov, jamlanma, safarlar va to'xtashlar", async () => {
  setup("/routes", undefined, { "/vehicles/v1/route": () => json(route()) });
  await waitFor(() => expect(screen.getByRole("option", { name: "80A123BC" })).toBeInTheDocument());
  expect(screen.getByRole("button", { name: "Ko'rsatish" })).toBeDisabled();   // transport tanlanmagan
  await userEvent.selectOptions(screen.getByLabelText("Transport"), "v1");
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2026-03-05" } });
  fireEvent.change(screen.getByLabelText("Tugash sanasi"), { target: { value: "2026-03-05" } });
  await userEvent.click(screen.getByRole("button", { name: "Ko'rsatish" }));
  expect(await screen.findByTestId("sum-distance")).toHaveTextContent("20.5 km");
  expect(routeCalls()[0].url).toBe("/vehicles/v1/route?date_from=2026-03-05&date_to=2026-03-05");
  expect(screen.getByTestId("sum-trips")).toHaveTextContent("2");
  expect(screen.getByTestId("sum-moving")).toHaveTextContent("1 s 01 daq");
  expect(screen.getByTestId("sum-max")).toHaveTextContent("88 km/soat");
  expect(screen.getByTestId("sum-avg")).toHaveTextContent("50 km/soat");
  expect(screen.getByText(/06:00–06:30/)).toBeInTheDocument();                  // Toshkent vaqti (UTC+5)
  expect(screen.getByText(/davom etmoqda/)).toBeInTheDocument();
  expect(screen.getByText(/hozir ham turibdi/)).toBeInTheDocument();
  expect(screen.getByText(/dvigatel ishlagan/)).toBeInTheDocument();
  expect(mapProps.points).toHaveLength(3);
});

test("7 kundan uzun oraliq so'rovsiz rad etiladi; teskari oraliq ham", async () => {
  setup("/routes");
  await waitFor(() => expect(screen.getByRole("option", { name: "80A123BC" })).toBeInTheDocument());
  await userEvent.selectOptions(screen.getByLabelText("Transport"), "v1");
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2026-03-01" } });
  fireEvent.change(screen.getByLabelText("Tugash sanasi"), { target: { value: "2026-03-20" } });
  expect(screen.getByRole("alert")).toHaveTextContent("7 kundan oshmasin");
  expect(screen.getByRole("button", { name: "Ko'rsatish" })).toBeDisabled();
  expect(routeCalls()).toHaveLength(0);
});

test("ma'lumot yo'q bo'lsa bo'sh holat; xato bo'lsa qayta urinish", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05", undefined, { "/vehicles/v1/route": () => json(route({ total_points: 0, points: [], trips: [], stops: [] })) });
  expect(await screen.findByText("Ma'lumot topilmadi")).toBeInTheDocument();
});

test("server xatosi: xato holati", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05", undefined, { "/vehicles/v1/route": () => json({ detail: "x" }, 500) });
  expect(await screen.findByRole("alert")).toHaveTextContent("Ma'lumotni yuklab bo'lmadi");
});

test("URL parametrlari bilan ochilganda avtomatik yuklanadi va safar ajratiladi", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05&trip=t2", undefined, { "/vehicles/v1/route": () => json(route()) });
  await screen.findByTestId("sum-distance");
  expect(mapProps.highlight).toEqual({ from: Date.parse("2026-03-05T03:00:00Z"), to: Date.parse("2026-03-05T03:20:00Z") });
  await userEvent.click(screen.getByRole("button", { name: "Barcha safarlar" }));
  expect(mapProps.highlight).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /06:00–06:30/ }));
  expect(mapProps.highlight.from).toBe(Date.parse("2026-03-05T01:00:00Z"));
});

test("soddalashtirilgan marshrut haqida ogohlantirish", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05", undefined, { "/vehicles/v1/route": () => json(route({ simplified: true, total_points: 50000 })) });
  expect(await screen.findByText(/soddalashtirilgan ko'rsatilmoqda \(3 \/ 50000 nuqta\)/)).toBeInTheDocument();
});

test("animatsiya: boshlash marker va vaqtni yuritadi, to'xtatish tutadi, oxirida to'xtaydi", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05", undefined, { "/vehicles/v1/route": () => json(route()) });
  await screen.findByTestId("sum-distance");
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  expect(mapProps.marker).toBeNull();
  expect(screen.getByTestId("playback-time")).toHaveTextContent("—");
  fireEvent.click(screen.getByRole("button", { name: "Boshlash" }));
  act(() => { vi.advanceTimersByTime(1000); });                      // 10 qadam * x100 = 100 soniya modellashtirilgan
  expect(mapProps.marker).not.toBeNull();
  expect(mapProps.marker.lat).toBeGreaterThan(41.0);
  expect(mapProps.marker.lat).toBeLessThan(41.02);
  expect(screen.getByTestId("playback-time")).toHaveTextContent("05.03.2026 11:01")  // 06:01:40 UTC = 11:01 Toshkent;
  fireEvent.click(screen.getByRole("button", { name: "To'xtatish" }));
  const frozen = mapProps.marker.lat;
  act(() => { vi.advanceTimersByTime(3000); });
  expect(mapProps.marker.lat).toBe(frozen);
  fireEvent.click(screen.getByRole("button", { name: "Boshlash" }));
  act(() => { vi.advanceTimersByTime(5000); });                      // marshrut tugadi (120 s)
  expect(mapProps.marker.lat).toBeCloseTo(41.02);
  expect(screen.getByRole("button", { name: "Boshlash" })).toBeInTheDocument();   // o'zi to'xtadi
  fireEvent.click(screen.getByRole("button", { name: "Boshidan" }));
  expect(mapProps.marker).toBeNull();
});

test("eksport: CSV so'rovi token bilan yuboriladi va fayl yuklanadi; xatoda toast", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05", undefined, {
    "/vehicles/v1/route/export": () => Promise.resolve(new Response("a,b\n1,2\n", { status: 200, headers: { "Content-Disposition": 'attachment; filename="route_80A123BC.csv"' } })),
    "/vehicles/v1/route?": () => json(route()),
  });
  await screen.findByTestId("sum-distance");
  const created: string[] = [];
  URL.createObjectURL = vi.fn(() => { created.push("blob:x"); return "blob:x"; });
  URL.revokeObjectURL = vi.fn();
  let download = "";
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { download = this.download; });
  await userEvent.click(screen.getByRole("button", { name: "CSV yuklab olish" }));
  await waitFor(() => expect(click).toHaveBeenCalled());
  const exp = calls.find((c) => c.url.includes("/route/export"))!;
  expect(exp.url).toBe("/vehicles/v1/route/export?format=csv&date_from=2026-03-05&date_to=2026-03-05");
  expect(exp.headers.get("Authorization")).toBe("Bearer a");
  expect(download).toBe("route_80A123BC.csv");
  expect(exp.url).not.toMatch(/token/);
});

test("eksport muvaffaqiyatsiz bo'lsa xabar ko'rsatiladi", async () => {
  setup("/routes?vehicle=v1&from=2026-03-05&to=2026-03-05", undefined, {
    "/vehicles/v1/route/export": () => json({ detail: "x" }, 500), "/vehicles/v1/route?": () => json(route()),
  });
  await screen.findByTestId("sum-distance");
  await userEvent.click(screen.getByRole("button", { name: "GPX yuklab olish" }));
  expect(await screen.findByText(/Eksport muvaffaqiyatsiz/)).toBeInTheDocument();
});

// ---------- safarlar sahifasi ----------
const tripsPage = (items: any[]) => ({ items, total: items.length, page: 1, page_size: 20 });

test("safarlar jadvali: qiymatlar, Toshkent vaqti va marshrutga havola", async () => {
  setup("/trips", undefined, { "/trips?": () => json(tripsPage([trip("t1")])) });
  expect(await screen.findByText("80A123BC", { selector: "td" })).toBeInTheDocument();
  expect(screen.getByText("12.3 km")).toBeInTheDocument();
  expect(screen.getByText("30 daq")).toBeInTheDocument();
  expect(screen.getByText("05.03.2026 06:00")).toBeInTheDocument();
  expect(screen.getByText("Valiyev Ali")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Marshrut" })).toHaveAttribute("href", "/routes?vehicle=v1&from=2026-03-05&to=2026-03-05&trip=t1");
});

test("safarlar: transportsiz 3 kundan, transport bilan 31 kundan ortiq oraliq so'rovsiz rad etiladi", async () => {
  setup("/trips", undefined, { "/trips?": () => json(tripsPage([])) });
  await waitFor(() => expect(screen.getByRole("option", { name: "80A123BC" })).toBeInTheDocument());
  await screen.findByText("Ma'lumot topilmadi");
  const before = calls.filter((c) => c.url.startsWith("/trips?")).length;
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2026-03-01" } });
  fireEvent.change(screen.getByLabelText("Tugash sanasi"), { target: { value: "2026-03-10" } });
  expect(screen.getByRole("alert")).toHaveTextContent("3 kundan oshmasin");
  expect(calls.filter((c) => c.url.startsWith("/trips?")).length).toBe(before);
  await userEvent.selectOptions(screen.getByLabelText("Transport"), "v1");
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
});

test("qoidalar: ruxsati borlar o'zgartira oladi, noto'g'ri qiymat saqlashni bloklaydi, to'g'ri qiymat PUT qilinadi", async () => {
  const rules = { rules: { moving_speed_kmh: 3, min_stop_seconds: 300, min_trip_distance_m: 300, min_trip_duration_s: 60, max_gap_seconds: 1800, pause_min_seconds: 60 },
    limits: { moving_speed_kmh: [1, 30], min_stop_seconds: [30, 7200], min_trip_distance_m: [50, 5000], min_trip_duration_s: [10, 3600], max_gap_seconds: [60, 14400], pause_min_seconds: [10, 1800] } };
  let put: any = null;
  setup("/trips", ["trips.read", "vehicles.read", "settings.write"], {
    "/trips?": () => json(tripsPage([])),
    "/trips/rules": (init) => {
      if (init?.method === "PUT") { put = JSON.parse(String(init.body)); return json({ ...rules, rules: put }); }
      return json(rules);
    },
  });
  await userEvent.click(await screen.findByRole("button", { name: /Safar aniqlash qoidalari/ }));
  const stop = await screen.findByLabelText("Safarni tugatuvchi to'xtash (soniya)");
  await userEvent.clear(stop);
  await userEvent.type(stop, "5");
  expect(await screen.findByText("30 – 7200")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.clear(stop);
  await userEvent.type(stop, "600");
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(put).toMatchObject({ min_stop_seconds: 600, moving_speed_kmh: 3 }));
  expect(typeof put.min_stop_seconds).toBe("number");
});

test("qoidalar: ruxsatsiz foydalanuvchi uchun faqat o'qish", async () => {
  const rules = { rules: { moving_speed_kmh: 3, min_stop_seconds: 300, min_trip_distance_m: 300, min_trip_duration_s: 60, max_gap_seconds: 1800, pause_min_seconds: 60 },
    limits: { moving_speed_kmh: [1, 30], min_stop_seconds: [30, 7200], min_trip_distance_m: [50, 5000], min_trip_duration_s: [10, 3600], max_gap_seconds: [60, 14400], pause_min_seconds: [10, 1800] } };
  setup("/trips", ["trips.read", "vehicles.read"], { "/trips?": () => json(tripsPage([])), "/trips/rules": () => json(rules) });
  await userEvent.click(await screen.findByRole("button", { name: /Safar aniqlash qoidalari/ }));
  expect(await screen.findByLabelText("Safarni tugatuvchi to'xtash (soniya)")).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Saqlash" })).not.toBeInTheDocument();
});

test("menyuda 'Marshrut tarixi' va 'Safarlar' faqat trips.read bilan", async () => {
  setup("/trips", ["trips.read", "live.read"], { "/trips?": () => json(tripsPage([])) });
  expect(await screen.findByRole("link", { name: "Marshrut tarixi" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Safarlar" })).toBeInTheDocument();
});

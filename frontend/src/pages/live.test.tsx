import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";
import { ago, liveStatus, withStatus } from "../lib/live";

let mapProps: any;
vi.mock("../components/LiveMap", () => ({ default: (p: any) => { mapProps = p; return <div data-testid="live-map" />; } }));

// ---------- sof funksiyalar ----------
const T = { online: 5, stale: 30 };
const NOW = Date.parse("2026-03-05T12:00:00Z");
const iso = (minAgo: number) => new Date(NOW - minAgo * 60_000).toISOString();

test("holat qoidasi: online faqat aloqa VA koordinata yangi bo'lsa", () => {
  expect(liveStatus({ seen_at: iso(1), gps_time: iso(1) }, NOW, T)).toBe("online");
  expect(liveStatus({ seen_at: iso(1), gps_time: iso(20) }, NOW, T)).toBe("stale"); // aloqa bor, koordinata eski
  expect(liveStatus({ seen_at: iso(10), gps_time: iso(10) }, NOW, T)).toBe("stale");
  expect(liveStatus({ seen_at: iso(120), gps_time: iso(120) }, NOW, T)).toBe("offline");
  expect(liveStatus({ seen_at: null, gps_time: null }, NOW, T)).toBe("offline");
  expect(liveStatus({ seen_at: iso(-60), gps_time: iso(-60) }, NOW, T)).toBe("stale"); // 1 soat oldinda: noto'g'ri soat
  expect(liveStatus({ seen_at: iso(0), gps_time: iso(-0.5) }, NOW, T)).toBe("online"); // qurilma soati 30 s oldinda: normal
});

test("eskirgan tezlik 'harakatda' hisoblanmaydi", () => {
  const base: any = { vehicle_id: "1", speed_kmh: 80, seen_at: iso(1), gps_time: iso(1) };
  expect(withStatus(base, NOW, T).moving).toBe(true);
  expect(withStatus({ ...base, seen_at: iso(200), gps_time: iso(200) }, NOW, T).moving).toBe(false);
  expect(withStatus({ ...base, speed_kmh: 2 }, NOW, T).moving).toBe(false);
});

test("ago()", () => {
  expect(ago(null, NOW)).toBe("—");
  expect(ago(iso(0.5), NOW)).toBe("30 soniya oldin");
  expect(ago(iso(5), NOW)).toBe("5 daqiqa oldin");
  expect(ago(iso(180), NOW)).toBe("3 soat oldin");
});

// ---------- sahifa ----------
class FakeWS {
  static instances: FakeWS[] = [];
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  constructor(public url: string) { FakeWS.instances.push(this); queueMicrotask(() => this.onopen?.()); }
  send(d: string) { this.sent.push(d); }
  close() {}
  push(o: unknown) { act(() => this.onmessage?.({ data: JSON.stringify(o) })); }
  serverClose(code: number) { return act(async () => { await this.onclose?.({ code }); }); }
}
const last = () => FakeWS.instances[FakeWS.instances.length - 1];

const veh = (o: any = {}) => ({ vehicle_id: "v1", plate_number: "80A123BC", name: "Isuzu", brand: null, model: null, driver_name: "Valiyev Ali",
  has_device: true, lat: 41.3, lon: 69.2, speed_kmh: 60, heading: 90, ignition: true, satellites: 9, gps_time: new Date().toISOString(),
  seen_at: new Date().toISOString(), status: "online", moving: true, ...o });
const old = (min: number) => new Date(Date.now() - min * 60_000).toISOString();

const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
let restCalls: string[];

function setup(perms = ["live.read"], rest?: (url: string) => Promise<Response>) {
  restCalls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
    const u = String(url).replace("/api/v1", "");
    if (u.endsWith("/auth/refresh")) { restCalls.push("refresh"); return json({ access_token: "a2", refresh_token: "r2" }); }
    if (u.endsWith("/auth/me")) return json({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions: perms });
    restCalls.push(u);
    return rest ? rest(u) : json({}, 404);
  });
  tokens.set("a", "r");
  const qc = new QueryClient();
  render(<QueryClientProvider client={qc}><AuthProvider><ToastProvider><MemoryRouter initialEntries={["/live"]}><AppRoutes /></MemoryRouter></ToastProvider></AuthProvider></QueryClientProvider>);
}

const mkHello = () => ({ type: "hello", server_time: new Date().toISOString(), online_max_minutes: 5, stale_max_minutes: 30 });
async function connected(vehicles: any[]) {
  await waitFor(() => expect(FakeWS.instances.length).toBeGreaterThan(0));
  await waitFor(() => expect(last().sent.length).toBe(1));
  last().push(mkHello());
  last().push({ type: "snapshot", vehicles });
}

beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); FakeWS.instances = []; mapProps = undefined; vi.stubGlobal("WebSocket", FakeWS); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

test("WebSocket ochilganda token birinchi xabarda yuboriladi (URL'da emas)", async () => {
  setup();
  await waitFor(() => expect(last()?.sent.length).toBe(1));
  expect(JSON.parse(last().sent[0])).toEqual({ type: "auth", token: "a2" }); // refresh'dan keyingi yangi token
  expect(last().url).not.toMatch(/token|a2/);
  expect(last().url).toMatch(/^wss?:\/\/.+\/api\/v1\/ws\/live$/);
});

test("snapshot: ro'yxat, holat hisoblagichlari va jonli indikator", async () => {
  setup();
  await connected([veh(), veh({ vehicle_id: "v2", plate_number: "01B222CD", status: "offline", moving: false, seen_at: old(300), gps_time: old(300), speed_kmh: 70 })]);
  expect(await screen.findByText("80A123BC")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Jonli");
  expect(screen.getByRole("button", { name: /^Barchasi \(2\)/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Online \(1\)/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Offline \(1\)/ })).toBeInTheDocument();
  expect(screen.getByText("60 km/soat")).toBeInTheDocument();
  expect(screen.queryByText("70 km/soat")).not.toBeInTheDocument(); // offline transport eski tezlikni ko'rsatmaydi
  expect(mapProps.vehicles).toHaveLength(2);
});

test("holat filtri va qidiruv", async () => {
  setup();
  await connected([veh(), veh({ vehicle_id: "v2", plate_number: "01B222CD", driver_name: null, name: null, seen_at: old(300), gps_time: old(300) })]);
  await screen.findByText("80A123BC");
  await userEvent.click(screen.getByRole("button", { name: /^Offline \(/ }));
  expect(screen.queryByText("80A123BC")).not.toBeInTheDocument();
  expect(screen.getByText("01B222CD")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /^Barchasi \(/ }));
  await userEvent.type(screen.getByLabelText("Qidirish..."), "valiyev");
  expect(screen.getByText("80A123BC")).toBeInTheDocument();
  expect(screen.queryByText("01B222CD")).not.toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText("Qidirish...")); await userEvent.type(screen.getByLabelText("Qidirish..."), "zzz");
  expect(screen.getByText("Mos transport topilmadi")).toBeInTheDocument();
});

test("tanlash: tafsilot paneli to'liq ma'lumot ko'rsatadi; eskirgan koordinata ogohlantirishi", async () => {
  setup();
  await connected([veh(), veh({ vehicle_id: "v3", plate_number: "10C333EF", seen_at: new Date().toISOString(), gps_time: old(20), ignition: null, has_device: true })]);
  await userEvent.click(await screen.findByText("80A123BC"));
  const d = await screen.findByTestId("live-detail");
  expect(within(d).getByText("Online · Harakatda")).toBeInTheDocument();
  expect(within(d).getByText("Valiyev Ali")).toBeInTheDocument();
  expect(within(d).getByText("60 km/soat")).toBeInTheDocument();
  expect(within(d).getByText("Yoqilgan")).toBeInTheDocument();
  expect(within(d).getByText("41.30000, 69.20000")).toBeInTheDocument();
  expect(mapProps.selectedId).toBe("v1");
  await userEvent.click(screen.getByText("10C333EF"));
  const d2 = await screen.findByTestId("live-detail");
  expect(within(d2).getByText("Noma'lum")).toBeInTheDocument(); // ignition noma'lum
  expect(within(d2).getByText(/Koordinata eskirgan/)).toBeInTheDocument();
  expect(within(d2).getByText("Eskirgan")).toBeInTheDocument(); // online emas
});

test("position xabari yangilaydi; eski yoki takror xabar e'tiborsiz qoldiriladi", async () => {
  setup();
  const t0 = new Date(Date.now() - 60_000).toISOString();
  await connected([veh({ gps_time: t0, seen_at: t0, speed_kmh: 10, lat: 41.0 })]);
  await screen.findByText("80A123BC");
  const t1 = new Date().toISOString();
  last().push({ type: "position", vehicle_id: "v1", lat: 41.5, lon: 69.5, speed_kmh: 77, heading: 10, ignition: true, gps_time: t1, seen_at: t1 });
  await waitFor(() => expect(screen.getByText("77 km/soat")).toBeInTheDocument());
  expect(mapProps.vehicles[0].lat).toBe(41.5);
  last().push({ type: "position", vehicle_id: "v1", lat: 1, lon: 1, speed_kmh: 5, gps_time: t0, seen_at: t0 }); // eskirgan
  last().push({ type: "position", vehicle_id: "v1", lat: 2, lon: 2, speed_kmh: 6, gps_time: t1, seen_at: t1 });  // takror
  expect(mapProps.vehicles[0].lat).toBe(41.5);
  expect(screen.getByText("77 km/soat")).toBeInTheDocument();
});

test("noma'lum transport uchun position kelsa snapshot REST orqali yangilanadi", async () => {
  setup(["live.read"], async (u) => u === "/live/vehicles"
    ? json({ server_time: new Date().toISOString(), online_max_minutes: 5, stale_max_minutes: 30,
             vehicles: [veh(), veh({ vehicle_id: "vNEW", plate_number: "99N999NN" })] })
    : json({}, 404));
  await connected([veh()]);
  await screen.findByText("80A123BC");
  const t = new Date().toISOString();
  last().push({ type: "position", vehicle_id: "vNEW", lat: 1, lon: 1, speed_kmh: 1, gps_time: t, seen_at: t });
  expect(await screen.findByText("99N999NN")).toBeInTheDocument();
  expect(restCalls).toContain("/live/vehicles");
});

test("4401 bo'lsa refresh qilib qayta ulanadi va yangi snapshot oladi", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout"] });
  setup();
  await vi.waitFor(() => expect(last()?.sent.length).toBe(1));
  const before = FakeWS.instances.length;
  last().push(mkHello());
  last().push({ type: "snapshot", vehicles: [veh()] });
  await last().serverClose(4401);
  expect(restCalls.filter((c) => c === "refresh").length).toBe(2); // boshlang'ich + 4401 dan keyin
  expect(screen.getByRole("status")).toHaveTextContent("Qayta ulanmoqda");
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  expect(FakeWS.instances.length).toBe(before + 1);
  await vi.waitFor(() => expect(last().sent.length).toBe(1));
  last().push(mkHello());
  last().push({ type: "snapshot", vehicles: [veh({ plate_number: "NEW1" })] });
  expect(screen.getByText("NEW1")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Jonli");
});

test("4403 (ruxsat yo'q) qayta ulanmaydi, xato holati ko'rsatiladi", async () => {
  setup();
  await waitFor(() => expect(last()?.sent.length).toBe(1));
  const n = FakeWS.instances.length;
  await last().serverClose(4403);
  expect(screen.getByRole("status")).toHaveTextContent("Aloqa uzildi");
  await new Promise((r) => setTimeout(r, 50));
  expect(FakeWS.instances.length).toBe(n);
});

test("kuzatish: koordinatasiz transport belgilanmaydi, tanlanganlar xaritaga uzatiladi", async () => {
  setup();
  await connected([veh(), veh({ vehicle_id: "v2", plate_number: "NOPOS", lat: null, lon: null, has_device: false, status: "offline", seen_at: null, gps_time: null })]);
  await screen.findByText("80A123BC");
  expect(screen.getByLabelText("Kuzatish: NOPOS")).toBeDisabled();
  await userEvent.click(screen.getByLabelText("Kuzatish: 80A123BC"));
  expect([...mapProps.followIds]).toEqual(["v1"]);
  await userEvent.click(screen.getByLabelText("Kuzatish: 80A123BC"));
  expect(mapProps.followIds.size).toBe(0);
  await userEvent.click(screen.getByText("NOPOS"));
  expect(await screen.findByText("GPS qurilma biriktirilmagan")).toBeInTheDocument();
  expect(screen.getByText("Koordinata yo'q")).toBeInTheDocument();
});

test("transport yo'q bo'lsa bo'sh holat", async () => {
  setup();
  await connected([]);
  expect(await screen.findByText("Hali transport qo'shilmagan")).toBeInTheDocument();
});

test("menyuda 'Jonli xarita' faqat live.read huquqi bilan", async () => {
  setup(["live.read"]);
  expect(await screen.findByRole("link", { name: "Jonli xarita" })).toBeInTheDocument();
});

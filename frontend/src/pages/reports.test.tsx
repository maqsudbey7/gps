import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import BarChart from "../components/BarChart";
import { ToastProvider } from "../components/ui";
import { addDays, todayStr, weekStart } from "../lib/format";

const json = (b: unknown, status = 200) => Promise.resolve(new Response(status === 204 ? null : JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
const page = (items: unknown[]) => ({ items, total: items.length, page: 1, page_size: 10 });
const KINDS = { max_days: 92, kinds: [
  { kind: "daily", label: "Kunlik hisobot", implemented: true, needs: ["anchor_date"] },
  { kind: "vehicle", label: "Transport hisoboti", implemented: true, needs: ["period", "vehicle_id"] },
  { kind: "driver", label: "Haydovchi hisoboti", implemented: true, needs: ["period"], optional: ["driver_id"] },
  { kind: "devices", label: "GPS qurilmalar hisoboti", implemented: true, needs: [] },
  { kind: "fuel", label: "Yoqilg'i hisoboti", implemented: false, needs: [], note: "Yoqilg'i datchigi ma'lumoti va kalibrovka jadvali kerak" }] };
const job = (o: any = {}) => ({ id: "j1", kind: "daily", format: "xlsx", params: { anchor_date: "2026-03-05" }, status: "done", error: null, file_name: "hisobot_daily_2026-03-05.xlsx",
  size_bytes: 5400, row_count: 3, created_at: "2026-03-05T07:00:00Z", finished_at: "2026-03-05T07:00:02Z", ...o });

type Call = { url: string; method: string; body: any; headers: Headers };
let calls: Call[];
function setup(path: string, perms: string[], routes: Record<string, (c: Call) => Promise<Response>> = {}) {
  calls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
    const c: Call = { url: String(url).replace("/api/v1", ""), method: init?.method ?? "GET", body: init?.body && typeof init.body === "string" ? JSON.parse(init.body) : undefined, headers: new Headers(init?.headers) };
    if (c.url.endsWith("/auth/refresh")) return json({ access_token: "a", refresh_token: "r" });
    if (c.url.endsWith("/auth/me")) return json({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions: perms });
    if (c.url.endsWith("/notifications/unread-count")) return json({ unread: 0 });
    calls.push(c);
    if (c.url.startsWith("/vehicles?")) return json(page([{ id: "v1", plate_number: "80A123BC", name: null }]));
    if (c.url.startsWith("/drivers?")) return json(page([{ id: "d1", first_name: "Ali", last_name: "Valiyev" }]));
    const key = `${c.method} ${c.url.split("?")[0]}`;
    for (const [k, h] of Object.entries(routes)) if (key === k) return h(c);
    return json({ detail: "not mocked " + key }, 404);
  });
  tokens.set("a", "r");
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><ToastProvider>
    <MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></ToastProvider></AuthProvider></QueryClientProvider>);
}
const sent = (m: string, url: string) => calls.find((c) => c.method === m && c.url === url);
const RW = ["reports.read", "reports.write", "vehicles.read", "drivers.read", "analytics.read"];
beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); });
afterEach(() => vi.useRealTimers());

// ---------- yordamchilar ----------
test("sana yordamchilari: hafta dushanbadan boshlanadi", () => {
  expect(weekStart("2026-03-05")).toBe("2026-03-02");   // payshanba
  expect(weekStart("2026-03-08")).toBe("2026-03-02");   // yakshanba
  expect(weekStart("2026-03-02")).toBe("2026-03-02");
  expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  expect(todayStr()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
});

test("BarChart: bo'sh ma'lumotda xabar, aks holda ustunlar va matnli tavsif", () => {
  const { rerender } = render(<BarChart title="Masofa" unit="km" data={[]} />);
  expect(screen.getByText("Tanlangan davrda ma'lumot yo'q")).toBeInTheDocument();
  rerender(<BarChart title="Masofa" unit="km" data={[{ label: "01.03", value: 5 }, { label: "02.03", value: 12.5 }]} />);
  expect(screen.getByRole("img")).toHaveAttribute("aria-label", "Masofa: 01.03 5 km, 02.03 12.5 km");
  expect(screen.getByText("12.5 km", { selector: "title", exact: false })).toBeInTheDocument();
  rerender(<BarChart title="T" unit="km" horizontal data={[{ label: "A1", value: 3 }]} />);
  expect(screen.getByRole("img")).toHaveAttribute("aria-label", "T: A1 3 km");
});

// ---------- hisobotlar sahifasi ----------
test("hisobot yaratish: kunlik, to'g'ri JSON yuboriladi va ro'yxatda holat ko'rinadi", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([job({ status: "queued" })])), "POST /reports": () => json(job({ status: "queued" }), 202) });
  await screen.findByRole("option", { name: "Kunlik hisobot" });
  fireEvent.change(screen.getByLabelText("Sana"), { target: { value: "2026-03-05" } });
  await userEvent.click(screen.getByLabelText("PDF"));
  await userEvent.click(screen.getByRole("button", { name: "Hisobot yaratish" }));
  await waitFor(() => expect(sent("POST", "/reports")).toBeTruthy());
  expect(sent("POST", "/reports")!.body).toEqual({ kind: "daily", format: "pdf", anchor_date: "2026-03-05" });
  expect(await screen.findByText("Navbatda")).toBeInTheDocument();
  expect(screen.getByText("05.03.2026")).toBeInTheDocument();
});

test("yozilmagan tur (yoqilg'i) tanlab bo'lmaydi va sababi ko'rsatiladi", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([])) });
  const opt = await screen.findByRole("option", { name: /Yoqilg'i hisoboti \(mavjud emas\)/ });
  expect(opt).toBeDisabled();
});

test("transport hisoboti: transport tanlanmaguncha yaratib bo'lmaydi; davr va transport yuboriladi", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([])), "POST /reports": () => json(job({ kind: "vehicle" }), 202) });
  await screen.findByRole("option", { name: "Transport hisoboti" });
  await userEvent.selectOptions(screen.getByLabelText("Hisobot turi"), "vehicle");
  expect(screen.getByRole("alert")).toHaveTextContent("Transport tanlang");
  expect(screen.getByRole("button", { name: "Hisobot yaratish" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2026-03-01" } });
  fireEvent.change(screen.getByLabelText("Tugash sanasi"), { target: { value: "2026-03-07" } });
  await userEvent.selectOptions(screen.getByLabelText("Transport"), "v1");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Hisobot yaratish" }));
  await waitFor(() => expect(sent("POST", "/reports")?.body).toEqual({ kind: "vehicle", format: "xlsx", date_from: "2026-03-01", date_to: "2026-03-07", vehicle_id: "v1" }));
});

test("davr tekshiruvlari: 92 kundan uzun, teskari va kelajak sana so'rovsiz rad etiladi", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([])) });
  await screen.findByRole("option", { name: "Haydovchi hisoboti" });
  await userEvent.selectOptions(screen.getByLabelText("Hisobot turi"), "driver");
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2025-01-01" } });
  fireEvent.change(screen.getByLabelText("Tugash sanasi"), { target: { value: "2025-06-30" } });
  expect(screen.getByRole("alert")).toHaveTextContent("92 kundan oshmasin");
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2025-07-01" } });
  expect(screen.getByRole("alert")).toHaveTextContent("tugash sanasidan keyin");
  expect(screen.getByRole("button", { name: "Hisobot yaratish" })).toBeDisabled();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("tezkor tanlovlar: 'Kecha' sanani o'zgartiradi, qurilmalar hisobotida sana maydoni yo'q", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([])) });
  await screen.findByRole("option", { name: "Kunlik hisobot" });
  await userEvent.click(screen.getByRole("button", { name: "Kecha" }));
  expect((screen.getByLabelText("Sana") as HTMLInputElement).value).toBe(addDays(todayStr(), -1));
  await userEvent.selectOptions(screen.getByLabelText("Hisobot turi"), "devices");
  expect(screen.queryByLabelText("Sana")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("Boshlanish sanasi")).not.toBeInTheDocument();
});

test("holatlar: tayyor (yuklab olish), xato (sabab ko'rinadi), muddati tugagan (yuklab olish yo'q)", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([
    job(), job({ id: "j2", status: "failed", error: "Qatorlar soni oshdi; davrni qisqartiring", file_name: null }), job({ id: "j3", status: "expired", file_name: null })])) });
  expect(await screen.findByText("Qatorlar soni oshdi; davrni qisqartiring")).toBeInTheDocument();
  expect(screen.getByText("Xato")).toBeInTheDocument();
  expect(screen.getByText("Muddati tugagan")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Yuklab olish" })).toHaveLength(1);
  expect(screen.getAllByText("5 KB")).toHaveLength(3);
});

test("tayyor hisobot token bilan yuklab olinadi (URL'da token yo'q)", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([job()])),
    "GET /reports/j1/download": () => Promise.resolve(new Response("PK", { status: 200, headers: { "Content-Disposition": 'attachment; filename="hisobot_daily_2026-03-05.xlsx"' } })) });
  URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn();
  let name = "";
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
  await userEvent.click(await screen.findByRole("button", { name: "Yuklab olish" }));
  await waitFor(() => expect(click).toHaveBeenCalled());
  const d = calls.find((c) => c.url === "/reports/j1/download")!;
  expect(d.headers.get("Authorization")).toBe("Bearer a");
  expect(name).toBe("hisobot_daily_2026-03-05.xlsx");
});

test("muddati o'tgan fayl (410) xabar beradi", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([job()])), "GET /reports/j1/download": () => json({ detail: "x" }, 410) });
  await userEvent.click(await screen.findByRole("button", { name: "Yuklab olish" }));
  expect(await screen.findByRole("status")).toBeInTheDocument();
});

test("bajarilayotgan ish bo'lsa ro'yxat o'zi yangilanadi (polling) va tayyor bo'lganda to'xtaydi", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });   // sahifa ochilishidan OLDIN: polling intervali soxta taymerda qo'yilsin
  let n = 0;
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([n++ < 1 ? job({ status: "running" }) : job()])) });
  await vi.waitFor(() => expect(screen.getByText("Tayyorlanmoqda")).toBeInTheDocument());
  expect(screen.queryByText("Tayyor")).not.toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
  await vi.waitFor(() => expect(screen.getByText("Tayyor")).toBeInTheDocument());
  const before = calls.filter((c) => c.url.startsWith("/reports?")).length;
  await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
  expect(calls.filter((c) => c.url.startsWith("/reports?")).length).toBe(before);                  // tayyor: polling to'xtadi
});

test("faqat o'qish huquqi: yaratish formasi va o'chirish yo'q, ro'yxat bor", async () => {
  setup("/reports", ["reports.read"], { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([job()])) });
  expect(await screen.findByRole("button", { name: "Yuklab olish" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Hisobot yaratish" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "O'chirish" })).not.toBeInTheDocument();
});

test("hisobotni o'chirish tasdiq bilan", async () => {
  setup("/reports", RW, { "GET /reports/kinds": () => json(KINDS), "GET /reports": () => json(page([job()])), "DELETE /reports/j1": () => json(null, 204) });
  const del = await screen.findByRole("button", { name: "O'chirish" });
  vi.spyOn(window, "confirm").mockReturnValueOnce(false);
  await userEvent.click(del);
  expect(sent("DELETE", "/reports/j1")).toBeUndefined();
  vi.spyOn(window, "confirm").mockReturnValueOnce(true);
  await userEvent.click(del);
  await waitFor(() => expect(sent("DELETE", "/reports/j1")).toBeTruthy());
});

// ---------- analitika ----------
const OV = { date_from: "2026-03-01", date_to: "2026-03-07",
  totals: { distance_km: 123.45, trips: 9, moving_s: 18000, work_s: 30000, idle_s: 12000, stopped_s: 6000, stops: 4, speeding: 3, max_speed: 88.2, avg_speed: 61.7, moving_pct: 60, active_vehicles: 2, vehicles: 3 },
  days: [{ date: "2026-03-01", distance_km: 40, trips: 3 }, { date: "2026-03-02", distance_km: 83.45, trips: 6 }],
  vehicles: [{ vehicle_id: "v1", plate_number: "80A123BC", name: null, distance_km: 100, trips: 7, moving_s: 14400, work_s: 25200, idle_s: 10800, moving_pct: 57.1, active_days: 2, active_days_pct: 28.6, max_speed: 88.2, speeding: 3 },
             { vehicle_id: "v2", plate_number: "01B222CD", name: null, distance_km: 0, trips: 0, moving_s: 0, work_s: 0, idle_s: 0, moving_pct: null, active_days: 0, active_days_pct: 0, max_speed: null, speeding: 0 }],
  drivers: [{ driver_id: null, name: "Haydovchi biriktirilmagan", distance_km: 123.45, trips: 9, moving_s: 18000, max_speed: 88.2, speeding: 3 }],
  devices_attention: [{ imei: "356938035643809", plate_number: "01B222CD", status: "offline", last_seen_at: null }],
  geofences: [{ geofence_id: "g1", name: "Ombor", visits: 2, inside_s: 5400 }],
  fuel: { available: false, note: "x" }, speeding_note: "Tezlik oshishlari faqat qoida yoqilgan davr uchun" };

test("analitika: ko'rsatkichlar, grafiklar va jadvallar API qiymatlaridan; yoqilg'i uchun halol izoh", async () => {
  setup("/analytics", RW, { "GET /analytics/overview": () => json(OV) });
  expect(await screen.findByTestId("kpi-distance")).toHaveTextContent("123.5 km");
  expect(screen.getByTestId("kpi-trips")).toHaveTextContent("9");
  expect(screen.getByTestId("kpi-moving")).toHaveTextContent("5.0 s");
  expect(screen.getByTestId("kpi-idle")).toHaveTextContent("3.3 s");
  expect(screen.getByTestId("kpi-moving_pct")).toHaveTextContent("60%");
  expect(screen.getByTestId("kpi-max")).toHaveTextContent("88 km/soat");
  expect(screen.getByTestId("kpi-active")).toHaveTextContent("2 / 3");
  expect(screen.getByRole("img", { name: /Kunlar bo'yicha masofa: 01\.03 40 km, 02\.03 83\.5 km/ })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /80A123BC 100 km/ })).toBeInTheDocument();           // masofasiz transport diagrammada yo'q
  expect(screen.getByRole("img", { name: /^Transportlar bo'yicha masofa/ }).getAttribute("aria-label")).not.toMatch(/01B222CD/);
  const vt = screen.getByRole("table", { name: "Transportdan foydalanish" });
  expect(within(vt).getByText("57%")).toBeInTheDocument();
  expect(within(vt).getByText("2 (29%)")).toBeInTheDocument();
  expect(within(vt).getAllByText("—").length).toBeGreaterThan(0);                              // harakatsiz transport: ulush yo'q ("0%" emas)
  expect(screen.getByText("Haydovchi biriktirilmagan")).toBeInTheDocument();
  expect(within(screen.getByRole("table", { name: "Geozonalar" })).getByText("1.5")).toBeInTheDocument();
  expect(within(screen.getByRole("table", { name: "Aloqasi yo'q qurilmalar" })).getByText("hech qachon")).toBeInTheDocument();
  expect(screen.getByText(/litr ko'rsatilmaydi/)).toBeInTheDocument();
});

test("analitika: davr/transport filtri so'rovga yoziladi; 31 kundan uzun oraliq so'rovsiz rad etiladi", async () => {
  setup("/analytics", RW, { "GET /analytics/overview": () => json(OV) });
  await screen.findByTestId("kpi-distance");
  await userEvent.selectOptions(await screen.findByLabelText("Transport"), "v1");
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2026-03-01" } });
  fireEvent.change(screen.getByLabelText("Tugash sanasi"), { target: { value: "2026-03-10" } });
  await userEvent.click(screen.getByRole("button", { name: "Ko'rsatish" }));
  await waitFor(() => expect(calls.some((c) => c.url === "/analytics/overview?date_from=2026-03-01&date_to=2026-03-10&vehicle_id=v1")).toBe(true));
  const before = calls.filter((c) => c.url.startsWith("/analytics")).length;
  fireEvent.change(screen.getByLabelText("Boshlanish sanasi"), { target: { value: "2026-01-01" } });
  expect(screen.getByRole("alert")).toHaveTextContent("31 kundan oshmasin");
  expect(screen.getByRole("button", { name: "Ko'rsatish" })).toBeDisabled();
  expect(calls.filter((c) => c.url.startsWith("/analytics")).length).toBe(before);
});

test("analitika: ma'lumot yo'q ogohlantirishi va aloqasi yo'q qurilma bo'lmasa 'hammasi yaxshi'", async () => {
  setup("/analytics", RW, { "GET /analytics/overview": () => json({ ...OV, totals: { ...OV.totals, trips: 0, distance_km: 0, moving_pct: null, max_speed: null, avg_speed: null }, days: [], vehicles: [], drivers: [], geofences: [], devices_attention: [] }) });
  expect(await screen.findByText("Tanlangan davrda ma'lumot yo'q", { selector: "p.rounded-lg" })).toBeInTheDocument();
  expect(screen.getByText("Barcha qurilmalar aloqada")).toBeInTheDocument();
  expect(screen.getByTestId("kpi-max")).toHaveTextContent("—");
});

test("analitika server xatosi: xato holati va menyudagi havolalar", async () => {
  setup("/analytics", RW, { "GET /analytics/overview": () => json({ detail: "x" }, 500) });
  expect(await screen.findByRole("alert")).toHaveTextContent("Ma'lumotni yuklab bo'lmadi");
  expect(screen.getByRole("link", { name: "Analitika" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Hisobotlar" })).toBeInTheDocument();
});

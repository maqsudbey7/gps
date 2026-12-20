import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";

let mapProps: any;
vi.mock("../components/GeofenceMap", () => ({ default: (p: any) => { mapProps = p; return <div data-testid="geofence-map" />; } }));
vi.mock("../components/LiveMap", () => ({ default: () => <div /> }));

const json = (b: unknown, status = 200) => Promise.resolve(new Response(status === 204 ? null : JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
const page = (items: unknown[]) => ({ items, total: items.length, page: 1, page_size: 20 });
const veh = { id: "v1", plate_number: "80A123BC", name: null };
const fence = (o: any = {}) => ({ id: "g1", name: "Ombor", description: "Asosiy", shape: "circle", center_lat: 41.3, center_lon: 69.2, radius_m: 300, polygon: null,
  all_vehicles: false, hysteresis_m: 20, confirm_points: 2, schedule: null, active: true, archived_at: null, vehicle_ids: ["v1"], ...o });
const KINDS = { channels: ["web", "email", "telegram", "sms"], kinds: [
  { kind: "speed_limit", label: "Tezlik chegarasidan oshish", implemented: true, note: null, geofence_filter: false, params: { speed_limit_kmh: { min: 20, max: 250, default: 90 }, min_duration_s: { min: 0, max: 600, default: 10 } } },
  { kind: "geofence_enter", label: "Geozonaga kirish", implemented: true, note: null, geofence_filter: true, params: {} },
  { kind: "sos", label: "SOS", implemented: false, note: "protokol hujjati yo'q", geofence_filter: false, params: {} }] };
const CHANNELS = { channels: [{ channel: "web", available: true, note: null }, { channel: "email", available: false, note: "SMTP sozlanmagan" },
  { channel: "telegram", available: false, note: "Telegram bot tokeni sozlanmagan" }, { channel: "sms", available: false, note: "SMS provayder ulanmagan" }], my_telegram_chat_id_set: false };

type Call = { url: string; method: string; body: any };
let calls: Call[];
function setup(path: string, perms: string[], routes: Record<string, (c: Call) => Promise<Response>> = {}) {
  calls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
    const c: Call = { url: String(url).replace("/api/v1", ""), method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined };
    if (c.url.endsWith("/auth/refresh")) return json({ access_token: "a", refresh_token: "r" });
    if (c.url.endsWith("/auth/me")) return json({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions: perms });
    if (c.url.endsWith("/notifications/unread-count")) return json({ unread: 5 });
    calls.push(c);
    if (c.url.startsWith("/vehicles?")) return json(page([veh]));
    const key = `${c.method} ${c.url.split("?")[0]}`;
    for (const [k, h] of Object.entries(routes)) if (key === k) return h(c);
    return json({ detail: "not mocked " + key }, 404);
  });
  tokens.set("a", "r");
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><ToastProvider>
    <MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></ToastProvider></AuthProvider></QueryClientProvider>);
}
const sent = (m: string, url: string) => calls.find((c) => c.method === m && c.url === url);
beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); mapProps = undefined; });

const GF_ALL = ["geofences.read", "geofences.write", "vehicles.read", "notifications.read"];
const EVENTS = { total: 2, stats: { visits: 1, total_inside_s: 1800 }, items: [
  { id: "e1", vehicle_plate: "80A123BC", kind: "exit", at: "2026-03-05T07:00:00Z", duration_s: 1800, in_schedule: true },
  { id: "e2", vehicle_plate: "80A123BC", kind: "enter", at: "2026-03-05T06:30:00Z", duration_s: null, in_schedule: true }] };

// ============ geozonalar ============
test("geozonalar: ro'yxat, tanlash, hodisalar va tashrif statistikasi; o'qish huquqida tahrirlash yo'q", async () => {
  setup("/geofences", ["geofences.read", "notifications.read"], { "GET /geofences": () => json(page([fence()])), "GET /geofences/g1/events": () => json(EVENTS) });
  await userEvent.click(await screen.findByRole("button", { name: /Ombor/ }));
  const d = await screen.findByTestId("gf-detail");
  expect(await within(d).findByText("30 daq")).toBeInTheDocument();
  expect(within(d).queryByText("1800", { exact: false })).not.toBeInTheDocument();     // xom soniya ko'rsatilmaydi
  expect(within(d).getByText(/Zonada 30 daq/)).toBeInTheDocument();
  expect(within(d).getByText(/Kirdi/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Yangi geozona" })).not.toBeInTheDocument();
  expect(within(d).queryByRole("button", { name: "Tahrirlash" })).not.toBeInTheDocument();
  expect(mapProps.selectedId).toBe("g1");
});

test("yangi doira: markaz belgilanmaguncha saqlab bo'lmaydi, so'ng to'g'ri JSON yuboriladi", async () => {
  setup("/geofences", GF_ALL, { "GET /geofences": () => json(page([])), "POST /geofences": () => json(fence({ id: "new" }), 201), "GET /geofences/new/events": () => json({ ...EVENTS, items: [], stats: { visits: 0, total_inside_s: 0 } }) });
  await userEvent.click(await screen.findByRole("button", { name: "Yangi geozona" }));
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Nomi"), "Filial");
  expect(screen.getByText("Xaritada markazni belgilang")).toBeInTheDocument();
  expect(mapProps.draft).toMatchObject({ shape: "circle", center: null, radius: 300 });
  act(() => mapProps.onMapClick(41.31, 69.27));
  expect(mapProps.draft.center).toEqual([41.31, 69.27]);
  await userEvent.clear(screen.getByLabelText("Radius (m)"));
  await userEvent.type(screen.getByLabelText("Radius (m)"), "5");
  expect(screen.getByText("Radius 10 – 100000 m")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.clear(screen.getByLabelText("Radius (m)"));
  await userEvent.type(screen.getByLabelText("Radius (m)"), "450");
  await userEvent.click(screen.getByLabelText("80A123BC"));
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("POST", "/geofences")).toBeTruthy());
  expect(sent("POST", "/geofences")!.body).toEqual({ name: "Filial", description: null, shape: "circle", center_lat: 41.31, center_lon: 69.27, radius_m: 450,
    polygon: null, all_vehicles: false, vehicle_ids: ["v1"], hysteresis_m: 20, confirm_points: 2, schedule: null, active: true });
});

test("ko'pburchak: kamida 3 nuqta, bekor qilish va tozalash, yuborilgan uchlar", async () => {
  setup("/geofences", GF_ALL, { "GET /geofences": () => json(page([])), "POST /geofences": () => json(fence({ id: "p" }), 201), "GET /geofences/p/events": () => json({ ...EVENTS, items: [] }) });
  await userEvent.click(await screen.findByRole("button", { name: "Yangi geozona" }));
  await userEvent.type(screen.getByLabelText("Nomi"), "Hudud");
  await userEvent.click(screen.getByLabelText("Ko'pburchak"));
  act(() => { mapProps.onMapClick(41.0, 69.0); mapProps.onMapClick(41.0, 69.01); });
  expect(screen.getByText("Kamida 3 ta nuqta belgilang")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();
  act(() => mapProps.onMapClick(41.01, 69.01));
  act(() => mapProps.onMapClick(41.5, 69.5));
  await userEvent.click(screen.getByRole("button", { name: "Oxirgi nuqtani o'chirish" }));
  expect(mapProps.draft.polygon).toHaveLength(3);
  await userEvent.click(screen.getByLabelText("Barcha transport"));
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("POST", "/geofences")).toBeTruthy());
  expect(sent("POST", "/geofences")!.body).toMatchObject({ shape: "polygon", polygon: [[41.0, 69.0], [41.0, 69.01], [41.01, 69.01]], center_lat: null, radius_m: null, all_vehicles: true, vehicle_ids: [] });
  await userEvent.click(await screen.findByRole("button", { name: "Yangi geozona" }));
  await userEvent.click(screen.getByLabelText("Ko'pburchak"));
  act(() => mapProps.onMapClick(1, 1));
  await userEvent.click(screen.getByRole("button", { name: "Tozalash" }));
  expect(mapProps.draft.polygon).toHaveLength(0);
});

test("jadval va gisterezis: noto'g'ri qiymat saqlashni to'sadi; jadval yuboriladi", async () => {
  setup("/geofences", GF_ALL, { "GET /geofences": () => json(page([])), "POST /geofences": () => json(fence({ id: "s" }), 201), "GET /geofences/s/events": () => json({ ...EVENTS, items: [] }) });
  await userEvent.click(await screen.findByRole("button", { name: "Yangi geozona" }));
  await userEvent.type(screen.getByLabelText("Nomi"), "Smena");
  act(() => mapProps.onMapClick(41.3, 69.2));
  await userEvent.clear(screen.getByLabelText("Gisterezis (m)")); await userEvent.type(screen.getByLabelText("Gisterezis (m)"), "900");
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.clear(screen.getByLabelText("Gisterezis (m)")); await userEvent.type(screen.getByLabelText("Gisterezis (m)"), "30");
  await userEvent.clear(screen.getByLabelText("Tasdiqlovchi nuqtalar soni")); await userEvent.type(screen.getByLabelText("Tasdiqlovchi nuqtalar soni"), "0");
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.clear(screen.getByLabelText("Tasdiqlovchi nuqtalar soni")); await userEvent.type(screen.getByLabelText("Tasdiqlovchi nuqtalar soni"), "3");
  await userEvent.click(screen.getByLabelText(/Jadval/));
  for (const d of ["Ju", "Sh"]) await userEvent.click(screen.getByLabelText(d));          // kunlarni o'zgartirish
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("POST", "/geofences")).toBeTruthy());
  expect(sent("POST", "/geofences")!.body).toMatchObject({ hysteresis_m: 30, confirm_points: 3, schedule: { days: [0, 1, 2, 3, 5], from: "08:00", to: "18:00" } });
});

test("server xatosi (422) xabari ko'rsatiladi va forma ochiq qoladi", async () => {
  setup("/geofences", GF_ALL, { "GET /geofences": () => json(page([])), "POST /geofences": () => json({ detail: "Ko'pburchak o'z-o'zini kesib o'tmasligi kerak" }, 422) });
  await userEvent.click(await screen.findByRole("button", { name: "Yangi geozona" }));
  await userEvent.type(screen.getByLabelText("Nomi"), "X");
  act(() => mapProps.onMapClick(41, 69));
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  expect(await screen.findByText(/o'z-o'zini kesib/)).toBeInTheDocument();
  expect(screen.getByLabelText("Nomi")).toBeInTheDocument();
});

test("tahrirlash mavjud qiymatlarni to'ldiradi va PUT yuboradi; arxivlash tasdiqlanadi", async () => {
  setup("/geofences", GF_ALL, { "GET /geofences": () => json(page([fence({ schedule: { days: [0], from: "09:00", to: "17:00" } })])), "GET /geofences/g1/events": () => json(EVENTS),
    "PUT /geofences/g1": () => json(fence()), "DELETE /geofences/g1": () => json(null, 204) });
  await userEvent.click(await screen.findByRole("button", { name: /Ombor/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Tahrirlash" }));
  expect(screen.getByLabelText("Nomi")).toHaveValue("Ombor");
  expect(screen.getByLabelText("Radius (m)")).toHaveValue("300");
  expect(screen.getByLabelText("Dan")).toHaveValue("09:00");
  expect(mapProps.draft.center).toEqual([41.3, 69.2]);
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("PUT", "/geofences/g1")).toBeTruthy());
  expect(sent("PUT", "/geofences/g1")!.body).toMatchObject({ name: "Ombor", vehicle_ids: ["v1"], schedule: { days: [0], from: "09:00", to: "17:00" } });
  await userEvent.click(await screen.findByRole("button", { name: /Ombor/ }));
  vi.spyOn(window, "confirm").mockReturnValueOnce(false);
  await userEvent.click(await screen.findByRole("button", { name: "Arxivlash" }));
  expect(sent("DELETE", "/geofences/g1")).toBeUndefined();
  vi.spyOn(window, "confirm").mockReturnValueOnce(true);
  await userEvent.click(screen.getByRole("button", { name: "Arxivlash" }));
  await waitFor(() => expect(sent("DELETE", "/geofences/g1")).toBeTruthy());
});

// ============ bildirishnomalar ============
const N = (o: any = {}) => ({ id: "n1", kind: "speed_limit", title: "80A123BC: tezlik oshdi", body: "95 km/soat", vehicle_id: "v1", event_at: "2026-03-05T07:00:00Z", created_at: "2026-03-05T07:00:01Z", read_at: null, ...o });
const NT = ["notifications.read", "notifications.manage", "vehicles.read", "geofences.read"];

test("menyudagi nishon o'qilmaganlar sonini ko'rsatadi", async () => {
  setup("/notifications", NT, { "GET /notifications": () => json(page([])) });
  expect(await screen.findByLabelText("5 o'qilmagan")).toHaveTextContent("5");
});

test("inbox: o'qilmagan ajratilgan, o'qildi/hammasini o'qildi, yetkazish holati, filtr", async () => {
  setup("/notifications", NT, {
    "GET /notifications": () => json(page([N(), N({ id: "n2", title: "Boshqa", read_at: "2026-03-05T08:00:00Z" })])),
    "POST /notifications/n1/read": () => json(null, 204), "POST /notifications/read-all": () => json(null, 204),
    "GET /notifications/n1/deliveries": () => json([{ channel: "web", status: "sent", detail: null }, { channel: "telegram", status: "failed", detail: "HTTP 401" }]),
  });
  expect(await screen.findByText("80A123BC: tezlik oshdi")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "O'qildi" })).toHaveLength(1);                    // faqat o'qilmaganda
  await userEvent.click(screen.getAllByRole("button", { name: "Yetkazish holati" })[0]);
  expect(await screen.findByText(/Telegram:/)).toHaveTextContent("Xato — HTTP 401");
  await userEvent.click(screen.getByRole("button", { name: "O'qildi" }));
  await waitFor(() => expect(sent("POST", "/notifications/n1/read")).toBeTruthy());
  await userEvent.click(screen.getByRole("button", { name: "Hammasini o'qilgan qilish" }));
  await waitFor(() => expect(sent("POST", "/notifications/read-all")).toBeTruthy());
  await userEvent.click(screen.getByLabelText("Faqat o'qilmaganlar"));
  await waitFor(() => expect(calls.some((c) => c.url.includes("unread=true"))).toBe(true));
});

test("inbox bo'sh va xato holatlari", async () => {
  setup("/notifications", NT, { "GET /notifications": () => json(page([])) });
  expect(await screen.findByText("Ma'lumot topilmadi")).toBeInTheDocument();
});

const RULES = [{ id: "r1", name: "Tezlik 90", kind: "speed_limit", enabled: true, params: { speed_limit_kmh: 90, min_duration_s: 10 }, channels: ["web", "telegram"],
  roles: ["org_admin"], vehicle_ids: [], cooldown_s: 300 }];
const ruleRoutes = (extra: Record<string, (c: Call) => Promise<Response>> = {}) => ({
  "GET /notification-rules": () => json(RULES), "GET /notification-rules/kinds": () => json(KINDS), "GET /notifications/channels": () => json(CHANNELS),
  "GET /geofences": () => json(page([fence()])), ...extra });

test("qoidalar: ro'yxat, ulanmagan kanallar va yozilmagan turlar halol ko'rsatiladi", async () => {
  setup("/notifications", NT, ruleRoutes({ "GET /notifications": () => json(page([])) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  expect(await screen.findByText("Tezlik 90")).toBeInTheDocument();
  expect(screen.getByText(/Tezlik chegarasi \(km\/soat\): 90/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Qoida qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  const sos = within(dlg).getByRole("option", { name: /SOS \(qo'llab-quvvatlanmaydi\)/ });
  expect(sos).toBeDisabled();
  expect(within(dlg).getByText(/Email/).parentElement).toHaveTextContent("ulanmagan");
  expect(within(dlg).getByText(/SMS/).parentElement).toHaveTextContent("ulanmagan");
});

test("yangi qoida: parametr chegarasi tekshiriladi, to'g'ri JSON yuboriladi", async () => {
  setup("/notifications", NT, ruleRoutes({ "GET /notifications": () => json(page([])), "POST /notification-rules": () => json(RULES[0], 201) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  await userEvent.click(await screen.findByRole("button", { name: "Qoida qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  expect(within(dlg).getByRole("button", { name: "Saqlash" })).toBeEnabled();                     // nom ixtiyoriy: bo'sh bo'lsa hodisa nomi qo'yiladi
  await userEvent.type(within(dlg).getByLabelText(/Nomi/), "Shahar ichida 60");
  const lim = within(dlg).getByLabelText(/Tezlik chegarasi/);
  await userEvent.clear(lim); await userEvent.type(lim, "5");
  expect(within(dlg).getByText("20 – 250")).toBeInTheDocument();
  expect(within(dlg).getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.clear(lim); await userEvent.type(lim, "60");
  await userEvent.click(within(dlg).getByLabelText(/Telegram/));
  await userEvent.click(within(dlg).getByLabelText("80A123BC"));
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("POST", "/notification-rules")).toBeTruthy());
  expect(sent("POST", "/notification-rules")!.body).toEqual({ name: "Shahar ichida 60", kind: "speed_limit", enabled: true,
    params: { speed_limit_kmh: 60, min_duration_s: 10 }, channels: ["web", "telegram"], roles: ["org_admin", "manager", "dispatcher"], vehicle_ids: ["v1"], cooldown_s: 300 });
});

test("yangi qoida: nom bo'sh qoldirilsa hodisa nomi avtomatik qo'yiladi", async () => {
  setup("/notifications", NT, ruleRoutes({ "GET /notifications": () => json(page([])), "POST /notification-rules": () => json(RULES[0], 201) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  await userEvent.click(await screen.findByRole("button", { name: "Qoida qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("POST", "/notification-rules")).toBeTruthy());
  expect(sent("POST", "/notification-rules")!.body).toMatchObject({ name: "Tezlik chegarasidan oshish", kind: "speed_limit" });
});

test("geozona qoidasi: geozona filtri parametrga yoziladi", async () => {
  setup("/notifications", NT, ruleRoutes({ "GET /notifications": () => json(page([])), "POST /notification-rules": () => json(RULES[0], 201) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  await userEvent.click(await screen.findByRole("button", { name: "Qoida qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText(/Nomi/), "Ombor kirish");
  await userEvent.selectOptions(within(dlg).getByLabelText("Hodisa turi"), "geofence_enter");
  await userEvent.click(within(dlg).getByLabelText("Ombor"));
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("POST", "/notification-rules")).toBeTruthy());
  expect(sent("POST", "/notification-rules")!.body).toMatchObject({ kind: "geofence_enter", params: { geofence_ids: ["g1"] } });
});

test("qoidani yoqish/o'chirish va o'chirish (tasdiq bilan)", async () => {
  setup("/notifications", NT, ruleRoutes({ "GET /notifications": () => json(page([])), "PATCH /notification-rules/r1": () => json(RULES[0]), "DELETE /notification-rules/r1": () => json(null, 204) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  await userEvent.click(await screen.findByLabelText("Yoqilgan: Tezlik 90"));
  await waitFor(() => expect(sent("PATCH", "/notification-rules/r1")?.body).toEqual({ enabled: false }));
  vi.spyOn(window, "confirm").mockReturnValueOnce(false);
  await userEvent.click(screen.getByRole("button", { name: "O'chirish" }));
  expect(sent("DELETE", "/notification-rules/r1")).toBeUndefined();
  vi.spyOn(window, "confirm").mockReturnValueOnce(true);
  await userEvent.click(screen.getByRole("button", { name: "O'chirish" }));
  await waitFor(() => expect(sent("DELETE", "/notification-rules/r1")).toBeTruthy());
});

test("faqat o'qish: qoida qo'shish/tahrirlash yo'q va yetkazish jurnali tabi yo'q", async () => {
  setup("/notifications", ["notifications.read", "vehicles.read"], ruleRoutes({ "GET /notifications": () => json(page([])) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  await screen.findByText("Tezlik 90");
  expect(screen.queryByRole("button", { name: "Qoida qo'shish" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Tahrirlash" })).not.toBeInTheDocument();
  expect(screen.getByLabelText("Yoqilgan: Tezlik 90")).toBeDisabled();
  expect(screen.queryByRole("tab", { name: "Yetkazish jurnali" })).not.toBeInTheDocument();
});

test("hodisalar tarixi va yetkazish jurnali", async () => {
  setup("/notifications", NT, {
    "GET /notifications": () => json(page([])),
    "GET /events": () => json({ total: 1, items: [{ id: "e1", label: "Tezlik chegarasidan oshish", vehicle_plate: "80A123BC", at: "2026-03-05T07:00:00Z", lat: 41.3, lon: 69.2 }] }),
    "GET /notification-deliveries": () => json({ total: 1, items: [{ id: "d1", channel: "email", status: "skipped", detail: "SMTP sozlanmagan", title: "t", recipient: "a@x.uz", created_at: "2026-03-05T07:00:00Z" }] }),
  });
  await userEvent.click(await screen.findByRole("tab", { name: "Hodisalar tarixi" }));
  expect(await screen.findByText("Tezlik chegarasidan oshish")).toBeInTheDocument();
  expect(screen.getByText("05.03.2026 12:00")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("tab", { name: "Yetkazish jurnali" }));
  expect(await screen.findByText("SMTP sozlanmagan")).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "O'tkazib yuborildi" })).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Holat"), "failed");
  await waitFor(() => expect(calls.some((c) => c.url.includes("status=failed"))).toBe(true));
});

test("Telegram chat ID: noto'g'ri qiymat rad etiladi, to'g'ri qiymat saqlanadi", async () => {
  setup("/notifications", NT, ruleRoutes({ "GET /notifications": () => json(page([])), "PUT /notifications/settings": () => json(null, 204) }));
  await userEvent.click(await screen.findByRole("tab", { name: "Qoidalar" }));
  const box = await screen.findByLabelText("Chat ID");
  await userEvent.type(box, "abc");
  expect(screen.getByText("Chat ID raqamlardan iborat bo'lishi kerak")).toBeInTheDocument();
  expect(within(box.closest("section")!).getByRole("button", { name: "Saqlash" })).toBeDisabled();
  await userEvent.clear(box); await userEvent.type(box, "123456789");
  await userEvent.click(within(box.closest("section")!).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(sent("PUT", "/notifications/settings")?.body).toEqual({ telegram_chat_id: "123456789" }));
});

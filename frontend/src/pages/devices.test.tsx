import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";

const ALL = ["live.read", "devices.read", "devices.write", "sim_cards.read", "sim_cards.write", "vehicles.read"];
const mk = (permissions: string[]) => ({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions });
const dev = (o = {}) => ({ id: "d1", imei: "356938035643809", model: "FMB920", manufacturer: "Teltonika", protocol: "teltonika", firmware: null,
  config: {}, status: "active", vehicle_id: null, sim_card_id: null, last_seen_at: null, last_lat: null, last_lon: null, last_gps_time: null,
  archived_at: null, connection_status: "offline", vehicle_plate: null, sim_phone: null, ...o });
const sim = (o = {}) => ({ id: "s1", phone: "+998901234567", iccid: null, operator: "Beeline", tariff: null, status: "active",
  activated_on: null, expires_on: null, note: null, archived_at: null, device_id: null, device_imei: null, ...o });
const page = (items: unknown[]) => ({ items, total: items.length, page: 1, page_size: 20 });

type Call = { url: string; method: string; body: any };
let calls: Call[];
const json = (b: unknown, status = 200) =>
  Promise.resolve(new Response(status === 204 ? null : JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));

function server(perms: string[], routes: Record<string, (c: Call) => Promise<Response>>) {
  calls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
    const c: Call = { url: String(url).replace("/api/v1", ""), method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined };
    if (c.url.endsWith("/auth/refresh")) return json({ access_token: "a", refresh_token: "r" });
    if (c.url.endsWith("/auth/me")) return json(mk(perms));
    calls.push(c);
    for (const [k, h] of Object.entries(routes)) if (`${c.method} ${c.url.split("?")[0]}` === k) return h(c);
    return json({ detail: "not mocked " + c.url }, 404);
  });
}
function mount(path: string) {
  tokens.set("a", "r");
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><AuthProvider><ToastProvider><MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></ToastProvider></AuthProvider></QueryClientProvider>);
}
beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); });

test("qurilmalar ro'yxati: IMEI, aloqa holati, 'hech qachon' va biriktirilmagan", async () => {
  server(ALL, { "GET /devices": () => json(page([dev(), dev({ id: "d2", imei: "490154203237518", connection_status: "online", last_seen_at: "2026-03-05T10:00:00Z", vehicle_plate: "80A123BC", vehicle_id: "v" })])) });
  mount("/devices");
  expect(await screen.findByText("356938035643809")).toBeInTheDocument();
  expect(screen.getByText("Offline", { selector: "span" })).toBeInTheDocument();
  expect(screen.getByText("Online", { selector: "span" })).toBeInTheDocument();
  expect(screen.getByText("Hech qachon")).toBeInTheDocument();
  expect(screen.getByText("05.03.2026 15:00")).toBeInTheDocument(); // UTC+5
  expect(screen.getByText("80A123BC")).toBeInTheDocument();
});

test("IMEI validatsiyasi so'rov yubormaydi; to'g'ri IMEI JSON bilan yuboriladi", async () => {
  server(ALL, { "GET /devices": () => json(page([])), "GET /sim-cards": () => json(page([])), "POST /devices": () => json(dev(), 201) });
  mount("/devices");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("IMEI"), "123");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("IMEI 15 ta raqamdan iborat bo'lishi kerak")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  await userEvent.clear(within(dlg).getByLabelText("IMEI"));
  await userEvent.type(within(dlg).getByLabelText("IMEI"), "356938035643809");
  await userEvent.selectOptions(within(dlg).getByLabelText("Protokol"), "teltonika");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ imei: "356938035643809", protocol: "teltonika", sim_card_id: null, model: null, config: {} }));
});

test("noto'g'ri JSON konfiguratsiya rad etiladi", async () => {
  server(ALL, { "GET /devices": () => json(page([])), "GET /sim-cards": () => json(page([])) });
  mount("/devices");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("IMEI"), "356938035643809");
  await userEvent.type(within(dlg).getByLabelText("Konfiguratsiya (JSON)"), "{{bad");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("JSON noto'g'ri")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("dublikat IMEI (409) xabari ko'rsatiladi", async () => {
  server(ALL, { "GET /devices": () => json(page([])), "GET /sim-cards": () => json(page([])), "POST /devices": () => json({ detail: "Bu IMEI allaqachon ro'yxatdan o'tgan" }, 409) });
  mount("/devices");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("IMEI"), "356938035643809");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await screen.findByText("Bu IMEI allaqachon ro'yxatdan o'tgan")).toBeInTheDocument();
});

test("transportga biriktirish va ajratish", async () => {
  server(ALL, {
    "GET /devices": () => json(page([dev(), dev({ id: "d2", imei: "490154203237518", vehicle_id: "v9", vehicle_plate: "01A001AA" })])),
    "GET /vehicles": () => json(page([{ id: "v1", plate_number: "80A123BC", name: null }])),
    "POST /devices/d1/attach": () => json(dev({ vehicle_id: "v1" })), "POST /devices/d2/detach": () => json(dev()),
  });
  mount("/devices");
  await screen.findByText("356938035643809");
  await userEvent.click(screen.getByRole("button", { name: "Biriktirish" }));
  const dlg = await screen.findByRole("dialog");
  await within(dlg).findByRole("option", { name: "80A123BC" });
  await userEvent.selectOptions(within(dlg).getByLabelText("Transport"), "v1");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.find((c) => c.url === "/devices/d1/attach")?.body).toEqual({ vehicle_id: "v1" }));
  await userEvent.click(screen.getByRole("button", { name: "Ajratish" }));
  await waitFor(() => expect(calls.some((c) => c.url === "/devices/d2/detach" && c.method === "POST")).toBe(true));
});

test("diagnostika: paket yo'q bo'lsa tushuntirish va 'tekshirilmagan' ogohlantirishi", async () => {
  server(ALL, {
    "GET /devices": () => json(page([dev()])),
    "GET /devices/d1/diagnostics": () => json({ connection_status: "offline", last_seen_at: null, seconds_since_last_seen: null, last_lat: null,
      last_lon: null, last_gps_time: null, protocol: "teltonika", protocol_verified: false, packets_24h: {}, recent_packets: [], has_packet_data: false }),
  });
  mount("/devices");
  await userEvent.click(await screen.findByRole("button", { name: "Diagnostika" }));
  expect(await screen.findByText("Protokol adapteri haqiqiy qurilmada hali tekshirilmagan")).toBeInTheDocument();
  expect(screen.getByText(/Hali paket kelmagan/)).toBeInTheDocument();
});

test("faqat o'qish huquqi: yozish tugmalari yo'q, diagnostika bor", async () => {
  server(["devices.read", "live.read"], { "GET /devices": () => json(page([dev()])) });
  mount("/devices");
  await screen.findByText("356938035643809");
  for (const n of ["Qo'shish", "Tahrirlash", "Biriktirish", "Arxivlash"]) expect(screen.queryByRole("button", { name: n })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Diagnostika" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "SIM-kartalar" })).not.toBeInTheDocument();
});

test("SIM sahifasi: ro'yxat, muddat o'tgan belgisi, balans haqida halol izoh", async () => {
  server(ALL, { "GET /sim-cards": () => json(page([sim({ expires_on: "2020-01-01", device_imei: "356938035643809" })])) });
  mount("/sim-cards");
  expect(await screen.findByText("+998901234567")).toBeInTheDocument();
  expect(screen.getByText("Muddati o'tgan")).toBeInTheDocument();
  expect(screen.getByText("356938035643809")).toBeInTheDocument();
  expect(screen.getByText(/Balans va trafik avtomatik ko'rsatilmaydi/)).toBeInTheDocument();
});

test("SIM formasi: ICCID va telefon validatsiyasi, to'g'ri JSON", async () => {
  server(ALL, { "GET /sim-cards": () => json(page([])), "POST /sim-cards": () => json(sim(), 201) });
  mount("/sim-cards");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Telefon raqami"), "abc");
  await userEvent.type(within(dlg).getByLabelText("ICCID"), "12");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("Telefon raqami noto'g'ri")).toBeInTheDocument();
  expect(within(dlg).getByText("ICCID 18–20 ta raqam bo'lishi kerak")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  await userEvent.clear(within(dlg).getByLabelText("Telefon raqami"));
  await userEvent.type(within(dlg).getByLabelText("Telefon raqami"), "+998901234567");
  await userEvent.clear(within(dlg).getByLabelText("ICCID"));
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ phone: "+998901234567", iccid: null, status: "active" }));
});

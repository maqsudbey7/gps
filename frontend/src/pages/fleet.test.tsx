import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";

const ALL = ["live.read", "vehicles.read", "vehicles.write", "drivers.read", "drivers.write", "devices.write", "fuel.write"];
const mk = (permissions: string[]) => ({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions });
const veh = (over = {}) => ({ id: "v1", plate_number: "80A123BC", name: null, brand: "Chevrolet", model: "Cobalt", year: 2020, vehicle_type: null,
  vin: null, odometer_km: 1200, status: "active", note: null, archived_at: null, driver_id: null, driver_name: "Valiyev Ali", ...over });
const page = (items: unknown[]) => ({ items, total: items.length, page: 1, page_size: 20 });

type Call = { url: string; method: string; body: unknown };
let calls: Call[];

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

function server(perms: string[], routes: Record<string, (c: Call) => Promise<Response>>) {
  calls = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
    const c = { url: String(url).replace("/api/v1", ""), method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined };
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
  return render(
    <QueryClientProvider client={qc}><AuthProvider><ToastProvider><MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></ToastProvider></AuthProvider></QueryClientProvider>,
  );
}

beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); });

test("transportlar ro'yxati va haydovchi nomi ko'rinadi", async () => {
  server(ALL, { "GET /vehicles": () => json(page([veh()])) });
  mount("/vehicles");
  expect(await screen.findByText("80A123BC")).toBeInTheDocument();
  expect(screen.getByText("Chevrolet Cobalt")).toBeInTheDocument();
  expect(screen.getByText("Valiyev Ali")).toBeInTheDocument();
});

test("bo'sh ro'yxat uchun 'topilmadi' holati", async () => {
  server(ALL, { "GET /vehicles": () => json(page([])) });
  mount("/vehicles");
  expect(await screen.findByText("Ma'lumot topilmadi")).toBeInTheDocument();
});

test("server xatosi: xato holati va qayta urinish", async () => {
  server(ALL, { "GET /vehicles": () => json({ detail: "boom" }, 500) });
  mount("/vehicles");
  expect(await screen.findByRole("alert")).toHaveTextContent("Ma'lumotni yuklab bo'lmadi");
  expect(screen.getByRole("button", { name: "Qayta urinish" })).toBeInTheDocument();
});

test("faqat o'qish huquqi: qo'shish/tahrirlash/arxiv tugmalari yo'q", async () => {
  server(["live.read", "vehicles.read"], { "GET /vehicles": () => json(page([veh()])) });
  mount("/vehicles");
  await screen.findByText("80A123BC");
  expect(screen.queryByRole("button", { name: "Qo'shish" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Tahrirlash" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Arxivlash" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Haydovchilar" })).not.toBeInTheDocument(); // menyuda ham yo'q
});

test("forma validatsiyasi: noto'g'ri VIN va yil so'rov yubormaydi", async () => {
  server(ALL, { "GET /vehicles": () => json(page([])), "POST /vehicles": () => json(veh(), 201) });
  mount("/vehicles");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Davlat raqami"), "80");
  await userEvent.type(within(dlg).getByLabelText("VIN"), "123");
  await userEvent.type(within(dlg).getByLabelText("Yil"), "1800");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("Kamida 3 ta belgi")).toBeInTheDocument();
  expect(within(dlg).getByText("VIN 17 ta belgi bo'lishi kerak")).toBeInTheDocument();
  expect(within(dlg).getByText("Yil 1950–2100 oralig'ida bo'lishi kerak")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("yangi transport: to'g'ri JSON yuboriladi (bo'sh maydonlar null, sonlar son)", async () => {
  server(ALL, { "GET /vehicles": () => json(page([])), "POST /vehicles": () => json(veh(), 201) });
  mount("/vehicles");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Davlat raqami"), "01A001AA");
  await userEvent.type(within(dlg).getByLabelText("Yil"), "2021");
  await userEvent.type(within(dlg).getByLabelText("Odometr (km)"), "150.5");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/vehicles")).toBe(true));
  const post = calls.find((c) => c.method === "POST")!;
  expect(post.body).toMatchObject({ plate_number: "01A001AA", year: 2021, odometer_km: 150.5, brand: null, vin: null, status: "active" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("dublikat raqam (409) xabari ko'rsatiladi, oyna ochiq qoladi", async () => {
  server(ALL, { "GET /vehicles": () => json(page([])), "POST /vehicles": () => json({ detail: "Bu davlat raqami allaqachon mavjud" }, 409) });
  mount("/vehicles");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Davlat raqami"), "01A001AA");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await screen.findByText("Bu davlat raqami allaqachon mavjud")).toBeInTheDocument();
  expect(screen.getByRole("dialog")).toBeInTheDocument();
});

test("arxivlash tasdiqlashdan keyin DELETE yuboradi; rad etilsa yubormaydi", async () => {
  server(ALL, { "GET /vehicles": () => json(page([veh()])), "DELETE /vehicles/v1": () => json(null, 204) });
  mount("/vehicles");
  await screen.findByText("80A123BC");
  vi.spyOn(window, "confirm").mockReturnValueOnce(false);
  await userEvent.click(screen.getByRole("button", { name: "Arxivlash" }));
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  vi.spyOn(window, "confirm").mockReturnValueOnce(true);
  await userEvent.click(screen.getByRole("button", { name: "Arxivlash" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/vehicles/v1")).toBe(true));
});

test("haydovchilar: telefon validatsiyasi va transportga biriktirish", async () => {
  const drv = { id: "d1", first_name: "Ali", last_name: "Valiyev", phone: null, license_number: null, license_expires_on: null,
    status: "active", note: null, archived_at: null, vehicle_id: null, vehicle_plate: null };
  server(ALL, {
    "GET /drivers": () => json(page([drv])), "GET /vehicles": () => json(page([veh()])),
    "POST /drivers/d1/assign": () => json({ ...drv, vehicle_id: "v1", vehicle_plate: "80A123BC" }),
  });
  mount("/drivers");
  await screen.findByText("Valiyev");
  expect(screen.getByText("Biriktirilmagan", { selector: "td" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Transportga biriktirish" }));
  const dlg = await screen.findByRole("dialog");
  await within(dlg).findByRole("option", { name: "80A123BC" });
  await userEvent.selectOptions(within(dlg).getByLabelText("Transport"), "v1");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.find((c) => c.url === "/drivers/d1/assign")?.body).toEqual({ vehicle_id: "v1" }));
});

test("haydovchi formasi: noto'g'ri telefon rad etiladi", async () => {
  server(ALL, { "GET /drivers": () => json(page([])), "POST /drivers": () => json({}, 201) });
  mount("/drivers");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Ism"), "Ali");
  await userEvent.type(within(dlg).getByLabelText("Familiya"), "Valiyev");
  await userEvent.type(within(dlg).getByLabelText("Telefon"), "abc");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("Telefon raqami noto'g'ri")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("transport sahifasi: hujjat muddati o'tgan bo'lsa belgi chiqadi", async () => {
  server(ALL, {
    "GET /vehicles/v1": () => json(veh()),
    "GET /vehicles/v1/documents": () => json([{ id: "d", doc_type: "insurance", number: "S-1", issued_on: "2020-01-01", expires_on: "2021-01-01", note: null }]),
    "GET /vehicles/v1/maintenance": () => json([]),
  });
  mount("/vehicles/v1");
  expect(await screen.findByText("Muddati o'tgan")).toBeInTheDocument();
  expect(screen.getByText(/01\.01\.2021/)).toBeInTheDocument();
});

test("haydovchi smenasi: belgilansa shift yuboriladi, belgilanmasa null", async () => {
  server(ALL, { "GET /drivers": () => json(page([])), "POST /drivers": () => json({}, 201) });
  mount("/drivers");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  let dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Ism"), "Ali");
  await userEvent.type(within(dlg).getByLabelText("Familiya"), "Valiyev");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ shift: null });
  calls.length = 0;
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Ism"), "Bobur");
  await userEvent.type(within(dlg).getByLabelText("Familiya"), "Karimov");
  await userEvent.click(within(dlg).getByLabelText("Smena belgilash"));
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ shift: { days: [0, 1, 2, 3, 4], from: "08:00", to: "18:00" } });
});

test("transport qo'shishda IMEI kiritilsa qurilma yaratiladi va biriktiriladi; IMEI noto'g'ri bo'lsa yuborilmaydi", async () => {
  server(ALL, {
    "GET /vehicles": () => json(page([])), "POST /vehicles": () => json({ id: "v9" }, 201),
    "POST /devices": () => json({ id: "dv9" }, 201), "POST /devices/dv9/attach": () => json({}),
    "PUT /fuel/vehicles/v9/sensor": () => json({}),
  });
  mount("/vehicles");
  await userEvent.click(await screen.findByRole("button", { name: "Qo'shish" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.type(within(dlg).getByLabelText("Davlat raqami"), "01Z999ZZ");
  await userEvent.type(within(dlg).getByLabelText("IMEI"), "12345");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("IMEI 15 ta raqamdan iborat bo'lishi kerak")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  await userEvent.clear(within(dlg).getByLabelText("IMEI"));
  await userEvent.type(within(dlg).getByLabelText("IMEI"), "356938035643809");
  await userEvent.type(within(dlg).getByLabelText("Yoqilg'i datchigi manbasi (IO)"), "io_9");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PUT" && c.url === "/fuel/vehicles/v9/sensor")).toBe(true));
  expect(calls.find((c) => c.url === "/devices")!.body).toMatchObject({ imei: "356938035643809", protocol: "teltonika" });
  expect(calls.find((c) => c.url === "/devices/dv9/attach")!.body).toEqual({ vehicle_id: "v9" });
  expect(calls.find((c) => c.method === "PUT")!.body).toMatchObject({ source: "io_9", calibration: [] });
});

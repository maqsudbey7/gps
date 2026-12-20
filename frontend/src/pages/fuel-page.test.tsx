import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";

const ALL = ["fuel.read", "fuel.write", "vehicles.read", "live.read"];
const mk = (permissions: string[]) => ({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: "o", permissions });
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


const veh = { id: "v1", plate_number: "01C333CC", name: null, brand: null, model: null, year: null, vehicle_type: null, vin: null, odometer_km: null, status: "active", note: null, archived_at: null, driver_id: null, driver_name: null };

test("datchikni sozlash: manba tanlanadi, bo'sh/to'la qiymatdan jadval tuziladi, litr ko'rinadi va saqlanadi", async () => {
  server(ALL, {
    "GET /vehicles": () => json(page([veh])), "GET /fuel/summary": () => json({ available: false, vehicles: [], events: [], totals: { refueled_l: 0, drained_l: 0, consumed_l: 0, distance_km: 0, l_per_100km: null }, uncalibrated: [], note: "" }),
    "GET /fuel/vehicles/v1/sensor": () => json({ configured: false, sensor: null, detected_sources: [{ key: "io_9", last: 2500, min: 2280, max: 2505, count: 10 }] }),
    "PUT /fuel/vehicles/v1/sensor": () => json({}),
  });
  mount("/fuel");
  await screen.findByRole("option", { name: "01C333CC" });
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Transport" }), "v1");
  await userEvent.click(await screen.findByRole("tab", { name: "Datchik va kalibrovka" }));
  await userEvent.click(await screen.findByRole("button", { name: /io_9/ }));
  await userEvent.type(screen.getByLabelText("Bak hajmi (l)"), "200");
  await userEvent.type(screen.getByLabelText("Bak BO'SH bo'lganda"), "500");
  await userEvent.type(screen.getByLabelText("Bak TO'LA bo'lganda"), "4500");
  await userEvent.click(screen.getByRole("button", { name: "Hisoblashni yoqish" }));
  const prev = await screen.findByTestId("fuel-preview");
  expect(prev).toHaveTextContent("100.0 l");            // 2500 -> yarim bak
  expect(prev).toHaveTextContent("50%");
  await userEvent.click(screen.getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ source: "io_9", tank_capacity_l: 200, calibration: [[500, 0], [4500, 200]] }));
});

test("bak hajmi kiritilmaguncha 'Hisoblashni yoqish' o'chirilgan; noto'g'ri manba saqlanmaydi", async () => {
  server(ALL, {
    "GET /vehicles": () => json(page([veh])), "GET /fuel/summary": () => json({ available: false, vehicles: [], events: [], totals: { refueled_l: 0, drained_l: 0, consumed_l: 0, distance_km: 0, l_per_100km: null }, uncalibrated: [], note: "" }),
    "GET /fuel/vehicles/v1/sensor": () => json({ configured: false, sensor: null, detected_sources: [] }),
  });
  mount("/fuel");
  await screen.findByRole("option", { name: "01C333CC" });
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Transport" }), "v1");
  await userEvent.click(await screen.findByRole("tab", { name: "Datchik va kalibrovka" }));
  expect(await screen.findByText(/Hali signal kelmagan/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Hisoblashni yoqish" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Saqlash" })).toBeDisabled();            // manba yo'q
});

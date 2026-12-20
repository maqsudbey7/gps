import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { tokens } from "../api/client";

const dash = {
  vehicles_total: 7, vehicles_moving: 3, vehicles_stopped: 2, vehicles_offline: 2,
  devices_total: 6, devices_online: 5, devices_stale: 1, devices_offline: 0, devices_unattached: 1,
  distance_today_km: null, trips_today: null, speed_violations_today: null, new_alerts: null,
};
const me = { id: "1", email: "a@x.uz", full_name: "Ali Valiyev", role_code: "org_admin", organization_id: "o", permissions: ["live.read", "vehicles.read", "vehicles.write", "drivers.read", "drivers.write"] };

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

function mount(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}><AuthProvider><MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></AuthProvider></QueryClientProvider>,
  );
}

beforeEach(() => { tokens.clear(); vi.restoreAllMocks(); });

test("login yo'q bo'lsa /login ga yo'naltiradi", async () => {
  mount("/");
  expect(await screen.findByRole("button", { name: "Kirish" })).toBeInTheDocument();
});

test("login validatsiyasi: bo'sh forma xato ko'rsatadi, so'rov yuborilmaydi", async () => {
  const f = vi.spyOn(globalThis, "fetch");
  mount("/login");
  await userEvent.click(await screen.findByRole("button", { name: "Kirish" }));
  expect(await screen.findAllByText("Majburiy maydon")).not.toHaveLength(0);
  expect(f).not.toHaveBeenCalled();
});

test("noto'g'ri parol xabari ko'rinadi", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(() => json({ detail: "Email yoki parol noto'g'ri" }, 401));
  mount("/login");
  await userEvent.type(await screen.findByLabelText("Email"), "a@x.uz");
  await userEvent.type(screen.getByLabelText("Parol"), "xxx");
  await userEvent.click(screen.getByRole("button", { name: "Kirish" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Email yoki parol noto'g'ri");
});

test("mfa_required bo'lsa kod maydoni chiqadi", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(() => json({ detail: "mfa_required" }, 401));
  mount("/login");
  await userEvent.type(await screen.findByLabelText("Email"), "a@x.uz");
  await userEvent.type(screen.getByLabelText("Parol"), "xxx");
  await userEvent.click(screen.getByRole("button", { name: "Kirish" }));
  expect(await screen.findByLabelText("Tasdiqlash kodi (2FA)")).toBeInTheDocument();
});

test("muvaffaqiyatli kirishdan keyin dashboard: raqamlar serverdan, mavjud bo'lmaganlar '—'", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
    const u = String(url);
    if (u.endsWith("/auth/login")) return json({ access_token: "a", refresh_token: "r", token_type: "bearer" });
    if (u.endsWith("/auth/me")) return json(me);
    if (u.endsWith("/dashboard")) return json(dash);
    return json({}, 404);
  });
  mount("/login");
  await userEvent.type(await screen.findByLabelText("Email"), "a@x.uz");
  await userEvent.type(screen.getByLabelText("Parol"), "Strong-Pass-123");
  await userEvent.click(screen.getByRole("button", { name: "Kirish" }));
  await waitFor(() => expect(screen.getByTestId("card-vehicles_total")).toHaveTextContent("7"));
  expect(screen.getByTestId("card-vehicles_moving")).toHaveTextContent("3");
  expect(screen.getByTestId("card-distance_today_km")).toHaveTextContent("—");
  expect(screen.getByText("Ali Valiyev")).toBeInTheDocument();
});

test("dashboard xatosida qayta urinish tugmasi chiqadi", async () => {
  tokens.set("a", "r");
  vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
    const u = String(url);
    if (u.endsWith("/auth/refresh")) return json({ access_token: "a2", refresh_token: "r2" });
    if (u.endsWith("/auth/me")) return json(me);
    return json({ detail: "boom" }, 500);
  });
  mount("/");
  expect(await screen.findByText("Ma'lumotni yuklab bo'lmadi")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Qayta urinish" })).toBeInTheDocument();
});

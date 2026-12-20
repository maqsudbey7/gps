import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ui";

const ALL = ["organizations.read", "organizations.write", "system.read"];
const mk = (permissions: string[]) => ({ id: "1", email: "a@x.uz", full_name: "Ali", role_code: "x", organization_id: null, permissions });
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


const org = (over = {}) => ({ id: "o1", name: "Navoiyazot MChJ", status: "active", created_at: null, users: 3, vehicles: 12, devices: 10, last_device_seen: null, ...over });

test("Super Admin: bosh sahifadan admin panelga yo'naltiriladi, tashkilotlar ko'rinadi", async () => {
  server(ALL, { "GET /admin/organizations": () => json({ items: [org()] }) });
  mount("/");
  expect(await screen.findByText("Navoiyazot MChJ")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /Super Admin paneli/ })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Transportlar" })).not.toBeInTheDocument();      // tashkilotsiz foydalanuvchiga tashkilot sahifalari ko'rsatilmaydi
});

test("tashkilotni bloklash tasdiqdan keyin PATCH yuboradi", async () => {
  server(ALL, { "GET /admin/organizations": () => json({ items: [org()] }), "PATCH /admin/organizations/o1": () => json(org({ status: "blocked" })) });
  mount("/admin");
  await screen.findByText("Navoiyazot MChJ");
  vi.spyOn(window, "confirm").mockReturnValueOnce(false);
  await userEvent.click(screen.getByRole("button", { name: "Bloklash" }));
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  vi.spyOn(window, "confirm").mockReturnValueOnce(true);
  await userEvent.click(screen.getByRole("button", { name: "Bloklash" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "blocked" }));
});

test("yangi tashkilot: validatsiya va yuborish", async () => {
  server(ALL, { "GET /admin/organizations": () => json({ items: [] }), "POST /admin/organizations": () => json(org(), 201) });
  mount("/admin");
  await userEvent.click(await screen.findByRole("button", { name: "Yangi tashkilot" }));
  const dlg = await screen.findByRole("dialog");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findAllByText("Majburiy maydon")).not.toHaveLength(0);
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  await userEvent.type(within(dlg).getByLabelText("Tashkilot nomi"), "Yangi MChJ");
  await userEvent.type(within(dlg).getByLabelText("Administrator ismi"), "Boss Bossov");
  await userEvent.type(within(dlg).getByLabelText("Administrator emaili"), "boss@new.uz");
  await userEvent.type(within(dlg).getByLabelText("Administrator paroli"), "short");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  expect(await within(dlg).findByText("Parol kamida 10 belgi")).toBeInTheDocument();
  await userEvent.clear(within(dlg).getByLabelText("Administrator paroli"));
  await userEvent.type(within(dlg).getByLabelText("Administrator paroli"), "Very-Strong-Pass-1");
  await userEvent.click(within(dlg).getByRole("button", { name: "Saqlash" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ name: "Yangi MChJ", admin_email: "boss@new.uz" }));
});

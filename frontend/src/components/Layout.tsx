import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import ErrorBoundary from "./ErrorBoundary";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";

// Faqat haqiqatan mavjud sahifalar. Yangi modul tayyor bo'lganda shu yerga qo'shiladi.
const NAV = [
  { to: "/", label: "nav.dashboard", end: true, perm: "live.read" },
  { to: "/live", label: "nav.live", end: false, perm: "live.read" },
  { to: "/routes", label: "nav.routes", end: false, perm: "trips.read" },
  { to: "/trips", label: "nav.trips", end: false, perm: "trips.read" },
  { to: "/geofences", label: "nav.geofences", end: false, perm: "geofences.read" },
  { to: "/analytics", label: "nav.analytics", end: false, perm: "analytics.read" },
  { to: "/reports", label: "nav.reports", end: false, perm: "reports.read" },
  { to: "/notifications", label: "nav.notifications", end: false, perm: "notifications.read", bell: true },
  { to: "/vehicles", label: "nav.vehicles", end: false, perm: "vehicles.read" },
  { to: "/drivers", label: "nav.drivers", end: false, perm: "drivers.read" },
  { to: "/devices", label: "nav.devices", end: false, perm: "devices.read" },
  { to: "/sim-cards", label: "nav.sims", end: false, perm: "sim_cards.read" },
];

export default function Layout() {
  const { user, logout, can } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  const unread = useQuery({ queryKey: ["unread-count"], queryFn: () => api<{ unread: number }>("/notifications/unread-count"),
    enabled: can("notifications.read"), refetchInterval: 30_000 });
  const unreadCount = unread.data?.unread ?? 0;
  return (
    <div className="flex min-h-screen">
      <aside className={`fixed inset-y-0 left-0 z-20 w-60 bg-brand-900 p-4 text-white transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="mb-6 text-lg font-semibold">{t("app.name")}</div>
        <nav className="space-y-1" aria-label={t("nav.menu")}>
          {NAV.filter((n) => can(n.perm)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} onClick={() => setOpen(false)}
              className={({ isActive }) => `block rounded-lg px-3 py-2 text-sm ${isActive ? "bg-brand-600" : "hover:bg-white/10"}`}>
              {t(n.label)}
              {n.bell && unreadCount > 0 && <span aria-label={`${unreadCount} ${t("nt.unread")}`} className="ml-2 rounded-full bg-red-500 px-2 text-xs">{unreadCount > 99 ? "99+" : unreadCount}</span>}
            </NavLink>
          ))}
        </nav>
      </aside>
      {open && <div className="fixed inset-0 z-10 bg-black/40 md:hidden" onClick={() => setOpen(false)} />}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3">
          <button className="md:hidden" aria-label={t("nav.menu")} onClick={() => setOpen(true)}>☰</button>
          <div className="ml-auto flex items-center gap-4 text-sm">
            <span>{user?.full_name}</span>
            <button onClick={logout} className="rounded-lg border border-slate-300 px-3 py-1 hover:bg-slate-100">{t("nav.logout")}</button>
          </div>
        </header>
        <main className="flex-1 p-4 md:p-6"><ErrorBoundary resetKey={loc.pathname}><Outlet /></ErrorBoundary></main>
      </div>
    </div>
  );
}

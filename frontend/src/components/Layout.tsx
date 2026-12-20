import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import ErrorBoundary from "./ErrorBoundary";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import Icon, { type IconName } from "./Icon";
import LangSwitch from "./LangSwitch";

// Faqat haqiqatan mavjud sahifalar. Yangi modul tayyor bo'lganda shu yerga qo'shiladi.
const GROUPS: Record<string, string> = { "nav.dashboard": "Monitoring", "nav.analytics": "Tahlil", "nav.vehicles": "Boshqaruv" };
const NAV = [
  { to: "/admin", label: "nav.admin", icon: "geofences" as IconName, end: false, perm: "organizations.read" },
  { to: "/", label: "nav.dashboard", icon: "dashboard" as IconName, end: true, perm: "live.read" },
  { to: "/live", label: "nav.live", icon: "live" as IconName, end: false, perm: "live.read" },
  { to: "/routes", label: "nav.routes", icon: "routes" as IconName, end: false, perm: "trips.read" },
  { to: "/trips", label: "nav.trips", icon: "trips" as IconName, end: false, perm: "trips.read" },
  { to: "/geofences", label: "nav.geofences", icon: "geofences" as IconName, end: false, perm: "geofences.read" },
  { to: "/analytics", label: "nav.analytics", icon: "analytics" as IconName, end: false, perm: "analytics.read" },
  { to: "/fuel", label: "nav.fuel", icon: "fuel" as IconName, end: false, perm: "fuel.read" },
  { to: "/reports", label: "nav.reports", icon: "reports" as IconName, end: false, perm: "reports.read" },
  { to: "/notifications", label: "nav.notifications", icon: "bell" as IconName, end: false, perm: "notifications.read", bell: true },
  { to: "/vehicles", label: "nav.vehicles", icon: "vehicles" as IconName, end: false, perm: "vehicles.read" },
  { to: "/drivers", label: "nav.drivers", icon: "drivers" as IconName, end: false, perm: "drivers.read" },
  { to: "/devices", label: "nav.devices", icon: "devices" as IconName, end: false, perm: "devices.read" },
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
      <aside className={`fixed inset-y-0 left-0 z-20 w-60 overflow-y-auto bg-brand-900 p-4 text-white transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="mb-6 flex items-center gap-2 px-1 text-lg font-semibold tracking-tight">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-brand-500"><Icon name="satellite" size={18} /></span>{t("app.name")}
        </div>
        <nav className="space-y-0.5" aria-label={t("nav.menu")}>
          {NAV.filter((n) => can(n.perm) && (n.perm === "organizations.read" ? true : user?.organization_id != null)).map((n) => (
            <div key={n.to}>
              {GROUPS[n.label] && <div className="mb-1 mt-4 px-3 text-[11px] font-semibold uppercase tracking-wider text-white/40">{GROUPS[n.label]}</div>}
              <NavLink to={n.to} end={n.end} onClick={() => setOpen(false)}
                className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${isActive ? "bg-brand-600 font-medium shadow-sm" : "text-white/80 hover:bg-white/10 hover:text-white"}`}>
                <Icon name={n.icon} />
                <span className="flex-1">{t(n.label)}</span>
                {n.bell && unreadCount > 0 && <span aria-label={`${unreadCount} ${t("nt.unread")}`} className="rounded-full bg-red-500 px-2 text-xs">{unreadCount > 99 ? "99+" : unreadCount}</span>}
              </NavLink>
            </div>
          ))}
        </nav>
      </aside>
      {open && <div className="fixed inset-0 z-10 bg-black/40 md:hidden" onClick={() => setOpen(false)} />}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-2.5 backdrop-blur">
          <button className="md:hidden" aria-label={t("nav.menu")} onClick={() => setOpen(true)}><Icon name="menu" size={22} /></button>
          <div className="ml-auto flex items-center gap-4 text-sm">
            <LangSwitch />
            <span className="flex items-center gap-2 text-slate-700"><span className="grid h-8 w-8 place-items-center rounded-full bg-brand-100 text-brand-600"><Icon name="user" size={16} /></span>{user?.full_name}</span>
            <button onClick={logout} className="flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-1.5 text-slate-700 hover:bg-slate-100"><Icon name="logout" size={16} />{t("nav.logout")}</button>
          </div>
        </header>
        <main className="flex-1 p-4 md:p-6"><ErrorBoundary resetKey={loc.pathname}><Outlet /></ErrorBoundary></main>
      </div>
    </div>
  );
}

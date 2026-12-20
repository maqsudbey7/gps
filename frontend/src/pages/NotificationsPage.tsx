import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, Modal, Pagination, QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { formatDateTime } from "../lib/format";
import type { ChannelInfo, Geofence, Notif, Page, Rule, RuleKind, Vehicle } from "../lib/types";

const ROLES = ["org_admin", "manager", "dispatcher", "viewer"];
type Tab = "inbox" | "rules" | "events" | "delivery";

function Inbox() {
  const qc = useQueryClient();
  const toast = useToast();
  const [unread, setUnread] = useState(false);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["inbox", { unread, page }], queryFn: () => api<Page<Notif>>(`/notifications?page=${page}&page_size=20${unread ? "&unread=true" : ""}`) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["inbox"] }); qc.invalidateQueries({ queryKey: ["unread-count"] }); };
  const read = useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/read`, { method: "POST" }), onSuccess: refresh });
  const readAll = useMutation({ mutationFn: () => api("/notifications/read-all", { method: "POST" }), onSuccess: refresh,
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  const deliveries = useQuery({ queryKey: ["nt-del", open], enabled: !!open, queryFn: () => api<{ channel: string; status: string; detail: string | null }[]>(`/notifications/${open}/deliveries`) });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={unread} onChange={(e) => { setUnread(e.target.checked); setPage(1); }} />{t("nt.unread_only")}</label>
        <button className={`${btnGhost} ml-auto`} onClick={() => readAll.mutate()}>{t("nt.read_all")}</button>
      </div>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.items.length === 0} refetch={list.refetch}>
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {list.data?.items.map((n) => (
            <li key={n.id} className={`p-3 ${n.read_at ? "" : "bg-brand-50"}`}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className={`text-sm ${n.read_at ? "" : "font-semibold"}`}>{n.title}</div>
                  <div className="text-sm text-slate-600">{n.body}</div>
                  <div className="mt-1 text-xs text-slate-400">{formatDateTime(n.event_at)}</div>
                </div>
                <div className="flex shrink-0 gap-2">
                  <button className={btnGhost} onClick={() => setOpen(open === n.id ? null : n.id)} aria-expanded={open === n.id}>{t("nt.deliveries")}</button>
                  {!n.read_at && <button className={btnGhost} onClick={() => read.mutate(n.id)}>{t("nt.mark_read")}</button>}
                </div>
              </div>
              {open === n.id && (
                <ul className="mt-2 space-y-1 text-xs" aria-label={t("nt.deliveries")}>
                  {deliveries.data?.map((d) => <li key={d.channel}>{t(`nt.channel.${d.channel}`)}: <b>{t(`nt.status.${d.status}`)}</b>{d.detail && ` — ${d.detail}`}</li>)}
                </ul>
              )}
            </li>
          ))}
        </ul>
        <Pagination page={page} pageSize={20} total={list.data?.total ?? 0} onPage={setPage} />
      </QueryState>
    </div>
  );
}

/** Hodisa nomi: tarjima bo'lsa o'sha, bo'lmasa serverdagi nom. */
const kindLabel = (kind: string, fallback?: string) => { const v = t(`nt.kind.${kind}`); return v === `nt.kind.${kind}` ? (fallback ?? kind) : v; };

function RuleForm({ rule, kinds, channels, vehicles, geofences, onClose }:
  { rule?: Rule; kinds: RuleKind[]; channels: ChannelInfo["channels"]; vehicles: Vehicle[]; geofences: Geofence[]; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const firstKind = kinds.find((k) => k.implemented)?.kind ?? "";
  const [kind, setKind] = useState(rule?.kind ?? firstKind);
  const meta = kinds.find((k) => k.kind === kind);
  const [name, setName] = useState(rule?.name ?? "");
  const [params, setParams] = useState<Record<string, string>>(() => Object.fromEntries(Object.entries(rule?.params ?? {}).filter(([k]) => k !== "geofence_ids").map(([k, v]) => [k, String(v)])));
  const [chs, setChs] = useState<string[]>(rule?.channels ?? ["web"]);
  const [roles, setRoles] = useState<string[]>(rule?.roles ?? ["org_admin", "manager", "dispatcher"]);
  const [vids, setVids] = useState<string[]>(rule?.vehicle_ids ?? []);
  const [gids, setGids] = useState<string[]>((rule?.params.geofence_ids as string[] | undefined) ?? []);
  const [cooldown, setCooldown] = useState(String(rule?.cooldown_s ?? 300));
  const [enabled, setEnabled] = useState(rule?.enabled ?? true);
  const toggle = (arr: string[], set: (v: string[]) => void, v: string) => set(arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

  const errors: Record<string, string> = {};
  if (meta) for (const [k, s] of Object.entries(meta.params)) {
    const raw = params[k] ?? String(s.default);
    const n = Number(raw);
    if (raw === "" || Number.isNaN(n) || n < s.min || n > s.max) errors[k] = `${s.min} – ${s.max}`;
  }
  if (Number(cooldown) < 0 || Number.isNaN(Number(cooldown))) errors.cooldown = "≥ 0";
  if (chs.length === 0) errors.channels = t("common.required");
  if (roles.length === 0) errors.roles = t("common.required");

  const save = useMutation({
    mutationFn: () => {
      const p: Record<string, unknown> = {};
      if (meta) for (const [k, s] of Object.entries(meta.params)) p[k] = Number(params[k] ?? s.default);
      if (meta?.geofence_filter && gids.length) p.geofence_ids = gids;
      const body = { name: name.trim() || kindLabel(kind, meta?.label), kind, enabled, params: p, channels: chs, roles, vehicle_ids: vids, cooldown_s: Number(cooldown) };
      return rule ? api(`/notification-rules/${rule.id}`, { method: "PATCH", body: JSON.stringify({ ...body, kind: undefined }) })
                  : api("/notification-rules", { method: "POST", body: JSON.stringify(body) });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["rules"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const hasErr = Object.keys(errors).length > 0;
  return (
    <Modal title={rule ? t("nt.rule.edit") : t("nt.rule.new")} onClose={onClose}>
      <form noValidate className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (!hasErr) save.mutate(); }}>
        <Field label={t("nt.rule.name")} error={errors.name}><input className={inputCls} placeholder={kindLabel(kind, meta?.label)} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label={t("nt.rule.kind")}>
          <select className={inputCls} value={kind} disabled={!!rule} onChange={(e) => { setKind(e.target.value); setParams({}); }}>
            {kinds.map((k) => <option key={k.kind} value={k.kind} disabled={!k.implemented}>{kindLabel(k.kind, k.label)}{k.implemented ? "" : ` (${t("nt.rule.unsupported")})`}</option>)}
          </select>
        </Field>
        {t(`nt.kind.${kind}.d`) !== `nt.kind.${kind}.d` && <p className="rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-900">{t(`nt.kind.${kind}.d`)}</p>}
        {meta && Object.entries(meta.params).map(([k, s]) => (
          <Field key={k} label={`${t(`nt.param.${k}`)} (${s.min}–${s.max})`} error={errors[k]}>
            <input inputMode="decimal" className={inputCls} value={params[k] ?? String(s.default)} onChange={(e) => setParams((p) => ({ ...p, [k]: e.target.value }))} />
          </Field>
        ))}
        {meta?.geofence_filter && (
          <fieldset><legend className="text-sm font-medium">{t("nt.rule.geofences")}</legend>
            <div className="mt-1 flex flex-wrap gap-3">{geofences.map((g) => (
              <label key={g.id} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={gids.includes(g.id)} onChange={() => toggle(gids, setGids, g.id)} />{g.name}</label>))}</div>
          </fieldset>
        )}
        <fieldset><legend className="text-sm font-medium">{t("nt.rule.channels")}</legend>
          <div className="mt-1 flex flex-wrap gap-4">{channels.map((c) => (
            <label key={c.channel} className="flex items-center gap-1 text-sm" title={c.note ?? ""}>
              <input type="checkbox" checked={chs.includes(c.channel)} onChange={() => toggle(chs, setChs, c.channel)} />
              {t(`nt.channel.${c.channel}`)}{!c.available && <span className="text-xs text-amber-700"> ({t("nt.channel.unavailable")})</span>}
            </label>))}</div>
          {errors.channels && <span role="alert" className="text-xs text-red-600">{errors.channels}</span>}
        </fieldset>
        <details className="rounded-xl border border-slate-200 p-3"><summary className="cursor-pointer text-sm font-medium text-slate-700">{t("nt.wiz.more")}</summary><div className="mt-3 space-y-3">
        <fieldset><legend className="text-sm font-medium">{t("nt.rule.roles")}</legend>
          <div className="mt-1 flex flex-wrap gap-4">{ROLES.map((r) => (
            <label key={r} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={roles.includes(r)} onChange={() => toggle(roles, setRoles, r)} />{t(`nt.role.${r}`)}</label>))}</div>
        </fieldset>
        <fieldset><legend className="text-sm font-medium">{t("nt.rule.vehicles")}</legend>
          <div className="mt-1 flex max-h-28 flex-wrap gap-3 overflow-y-auto">{vehicles.map((v) => (
            <label key={v.id} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={vids.includes(v.id)} onChange={() => toggle(vids, setVids, v.id)} />{v.plate_number}</label>))}</div>
        </fieldset>
        <Field label={t("nt.rule.cooldown")} error={errors.cooldown}><input inputMode="numeric" className={inputCls} value={cooldown} onChange={(e) => setCooldown(e.target.value)} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />{t("nt.rule.enabled")}</label>
        </div></details>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
          <button className={btnPrimary} disabled={hasErr || save.isPending}>{t("common.save")}</button>
        </div>
      </form>
    </Modal>
  );
}

function Rules() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState<Rule | "new" | null>(null);
  const rules = useQuery({ queryKey: ["rules"], queryFn: () => api<Rule[]>("/notification-rules") });
  const kinds = useQuery({ queryKey: ["rule-kinds"], queryFn: () => api<{ kinds: RuleKind[] }>("/notification-rules/kinds") });
  const ch = useQuery({ queryKey: ["channels"], queryFn: () => api<ChannelInfo>("/notifications/channels") });
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const geos = useQuery({ queryKey: ["geofences", "all"], queryFn: () => api<Page<Geofence>>("/geofences?page_size=100") });
  const del = useMutation({ mutationFn: (id: string) => api(`/notification-rules/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rules"] }), onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  const toggle = useMutation({ mutationFn: (r: Rule) => api(`/notification-rules/${r.id}`, { method: "PATCH", body: JSON.stringify({ enabled: !r.enabled }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rules"] }) });
  const canManage = can("notifications.manage");
  const label = (k: string) => kinds.data?.kinds.find((x) => x.kind === k)?.label ?? k;
  return (
    <div className="space-y-3">
      {canManage && <div className="text-right"><button className={btnPrimary} disabled={!kinds.data || !ch.data} onClick={() => setEditing("new")}>{t("nt.rules.add")}</button></div>}
      <QueryState isLoading={rules.isLoading} isError={rules.isError} empty={false} refetch={rules.refetch}>
        {rules.data?.length === 0 && <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-slate-500">{t("nt.rule.none")}</p>}
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {rules.data?.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-3 p-3 text-sm">
              <div className="min-w-0 flex-1">
                <div className="font-medium">{r.name} <span className="text-xs font-normal text-slate-500">· {label(r.kind)}</span></div>
                <div className="text-xs text-slate-500">
                  {r.channels.map((c) => t(`nt.channel.${c}`)).join(", ")} · {r.vehicle_ids.length ? `${r.vehicle_ids.length} ta transport` : t("nt.rule.all_vehicles")}
                  {Object.entries(r.params).filter(([k]) => k !== "geofence_ids").map(([k, v]) => ` · ${t(`nt.param.${k}`)}: ${v}`).join("")}
                </div>
              </div>
              <label className="flex items-center gap-1"><input type="checkbox" checked={r.enabled} disabled={!canManage} onChange={() => toggle.mutate(r)} aria-label={`${t("nt.rule.enabled")}: ${r.name}`} />{t("nt.rule.enabled")}</label>
              {canManage && <button className={btnGhost} onClick={() => setEditing(r)}>{t("common.edit")}</button>}
              {canManage && <button className={btnGhost} onClick={() => confirm(t("nt.rule.delete_confirm")) && del.mutate(r.id)}>{t("common.delete")}</button>}
            </li>
          ))}
        </ul>
      </QueryState>
      {editing && kinds.data && ch.data && (
        <RuleForm rule={editing === "new" ? undefined : editing} kinds={kinds.data.kinds} channels={ch.data.channels}
          vehicles={vehicles.data?.items ?? []} geofences={geos.data?.items ?? []} onClose={() => setEditing(null)} />
      )}
      <TelegramBox info={ch.data} />
      <PhoneBox info={ch.data} />
    </div>
  );
}

function PhoneBox({ info }: { info?: ChannelInfo }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState("");
  const digits = v.replace(/[\s+()-]/g, "");
  const bad = digits !== "" && !/^998\d{9}$/.test(digits);
  const save = useMutation({ mutationFn: () => api("/notifications/settings", { method: "PUT", body: JSON.stringify({ phone: digits || null }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["channels"] }); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  const sms = info?.channels.find((c) => c.channel === "sms");
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="font-semibold text-brand-900">SMS</h2>
      <p className="mt-1 text-xs text-slate-500">{t("nt.phone")}{sms && !sms.available && ` (${sms.note})`}{info?.my_phone_set && " ✓"}</p>
      <form className="mt-2 flex items-start gap-2" noValidate onSubmit={(e) => { e.preventDefault(); if (!bad) save.mutate(); }}>
        <Field label={t("nt.phone")} error={bad ? t("nt.phone.invalid") : undefined}><input className={`${inputCls} w-56`} inputMode="tel" placeholder="998901234567" value={v} onChange={(e) => setV(e.target.value)} /></Field>
        <button className={`${btnPrimary} mt-6`} disabled={bad || save.isPending}>{t("nt.phone.save")}</button>
      </form>
    </section>
  );
}

function TelegramBox({ info }: { info?: ChannelInfo }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState("");
  const bad = v !== "" && !/^-?\d{5,20}$/.test(v.trim());
  const save = useMutation({ mutationFn: () => api("/notifications/settings", { method: "PUT", body: JSON.stringify({ telegram_chat_id: v.trim() || null }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["channels"] }); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  const tg = info?.channels.find((c) => c.channel === "telegram");
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="font-semibold text-brand-900">{t("nt.telegram.title")}</h2>
      <p className="mt-1 text-xs text-slate-500">{t("nt.telegram.hint")}{tg && !tg.available && ` (${tg.note})`}{info?.my_telegram_chat_id_set && " ✓"}</p>
      <form className="mt-2 flex items-start gap-2" noValidate onSubmit={(e) => { e.preventDefault(); if (!bad) save.mutate(); }}>
        <Field label="Chat ID" error={bad ? t("nt.telegram.invalid") : undefined}><input className={`${inputCls} w-56`} value={v} onChange={(e) => setV(e.target.value)} /></Field>
        <button className={`${btnPrimary} mt-6`} disabled={bad || save.isPending}>{t("nt.telegram.save")}</button>
      </form>
    </section>
  );
}

function EventsHistory() {
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["events", page], queryFn: () => api<{ total: number; items: { id: string; label: string; vehicle_plate: string | null; at: string; lat: number | null; lon: number | null }[] }>(`/events?page=${page}&page_size=30`) });
  return (
    <QueryState isLoading={q.isLoading} isError={q.isError} empty={q.data?.items.length === 0} refetch={q.refetch}>
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-slate-500"><tr>{["nt.events.at", "nt.events.kind", "nt.events.vehicle", "nt.events.place"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}</tr></thead>
          <tbody>{q.data?.items.map((e) => (
            <tr key={e.id} className="border-t border-slate-100"><td className="px-3 py-2">{formatDateTime(e.at)}</td><td className="px-3 py-2">{e.label}</td>
              <td className="px-3 py-2 font-medium">{e.vehicle_plate}</td><td className="px-3 py-2">{e.lat != null ? `${e.lat.toFixed(5)}, ${e.lon?.toFixed(5)}` : "—"}</td></tr>))}</tbody>
        </table>
      </div>
      <Pagination page={page} pageSize={30} total={q.data?.total ?? 0} onPage={setPage} />
    </QueryState>
  );
}

function DeliveryLog() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["del-log", status, page], queryFn: () => api<{ total: number; items: { id: string; channel: string; status: string; detail: string | null; title: string; recipient: string; created_at: string }[] }>(
    `/notification-deliveries?page=${page}&page_size=30${status ? `&status=${status}` : ""}`) });
  return (
    <div className="space-y-3">
      <select aria-label={t("nt.delivery.status")} className={`${inputCls} !mt-0 w-48`} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
        <option value="">{t("common.all")}</option>{["pending", "sent", "failed", "skipped"].map((s) => <option key={s} value={s}>{t(`nt.status.${s}`)}</option>)}
      </select>
      <QueryState isLoading={q.isLoading} isError={q.isError} empty={q.data?.items.length === 0} refetch={q.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500"><tr>{["nt.events.at", "nt.delivery.recipient", "nt.delivery.channel", "nt.delivery.status", "nt.delivery.detail"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}</tr></thead>
            <tbody>{q.data?.items.map((d) => (
              <tr key={d.id} className="border-t border-slate-100"><td className="px-3 py-2">{formatDateTime(d.created_at)}</td><td className="px-3 py-2">{d.recipient}</td>
                <td className="px-3 py-2">{t(`nt.channel.${d.channel}`)}</td><td className="px-3 py-2">{t(`nt.status.${d.status}`)}</td><td className="px-3 py-2 text-slate-500">{d.detail ?? "—"}</td></tr>))}</tbody>
          </table>
        </div>
        <Pagination page={page} pageSize={30} total={q.data?.total ?? 0} onPage={setPage} />
      </QueryState>
    </div>
  );
}

export default function NotificationsPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>("inbox");
  useEffect(() => { document.title = `${t("nt.title")} — NAVOI GPS EXPORT`; }, []);
  const tabs: Tab[] = ["inbox", "rules", "events", ...(can("notifications.manage") ? ["delivery" as Tab] : [])];
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold text-brand-900">{t("nt.title")}</h1>
      <div role="tablist" className="flex gap-2 border-b border-slate-200">
        {tabs.map((x) => (
          <button key={x} role="tab" aria-selected={tab === x} onClick={() => setTab(x)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === x ? "border-brand-600 font-medium text-brand-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>{t(`nt.tab.${x}`)}</button>
        ))}
      </div>
      {tab === "inbox" && <Inbox />}
      {tab === "rules" && <Rules />}
      {tab === "events" && <EventsHistory />}
      {tab === "delivery" && <DeliveryLog />}
    </div>
  );
}

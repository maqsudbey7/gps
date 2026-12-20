import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../api/client";
import Icon from "../components/Icon";
import { Field, Modal, QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { formatDateTime } from "../lib/format";

interface Org { id: string; name: string; status: string; created_at: string | null; users: number; vehicles: number; devices: number; last_device_seen: string | null }
interface AdminDevice { id: string; imei: string; organization: string; protocol: string | null; status: string; attached: boolean; last_seen_at: string | null; archived: boolean }
interface SystemInfo { time: string; env: string; database: string; live_bus: string; protocols_enabled: string[]; organizations: number; organizations_blocked: number;
  users: number; vehicles: number; devices: number; devices_online_5m: number; gps_points_24h: number; packets_24h: Record<string, number>; note: string }

const schema = z.object({
  name: z.string().min(2, t("common.required")), admin_full_name: z.string().min(2, t("common.required")),
  admin_email: z.string().min(1, t("common.required")).email(t("login.invalid_email")), admin_password: z.string().min(10, t("adm.pw_short")),
});
type Form = z.infer<typeof schema>;

function NewOrg({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { register, handleSubmit, formState: { errors } } = useForm<Form>({ resolver: zodResolver(schema) });
  const save = useMutation({ mutationFn: (v: Form) => api("/admin/organizations", { method: "POST", body: JSON.stringify(v) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-orgs"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  return (
    <Modal title={t("adm.org_new")} onClose={onClose}>
      <form noValidate onSubmit={handleSubmit((v) => save.mutate(v))} className="grid gap-3">
        <Field label={t("adm.org_name")} error={errors.name?.message}><input className={inputCls} {...register("name")} /></Field>
        <Field label={t("adm.admin_name")} error={errors.admin_full_name?.message}><input className={inputCls} {...register("admin_full_name")} /></Field>
        <Field label={t("adm.admin_email")} error={errors.admin_email?.message}><input type="email" className={inputCls} {...register("admin_email")} /></Field>
        <Field label={t("adm.admin_password")} error={errors.admin_password?.message}><input type="password" autoComplete="new-password" className={inputCls} {...register("admin_password")} /></Field>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
          <button className={btnPrimary} disabled={save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</button>
        </div>
      </form>
    </Modal>
  );
}

function Orgs() {
  const qc = useQueryClient();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const q = useQuery({ queryKey: ["admin-orgs"], queryFn: () => api<{ items: Org[] }>("/admin/organizations") });
  const toggle = useMutation({ mutationFn: (o: Org) => api(`/admin/organizations/${o.id}`, { method: "PATCH", body: JSON.stringify({ status: o.status === "active" ? "blocked" : "active" }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-orgs"] }), onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  return (
    <section className="space-y-3">
      <div className="flex justify-end"><button className={btnPrimary} onClick={() => setAdding(true)}>{t("adm.org_new")}</button></div>
      <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm" aria-label={t("adm.tab.orgs")}>
            <thead><tr>{["adm.org_name", "common.status", "adm.users", "adm.vehicles", "adm.devices", "adm.last_seen", "common.actions"].map((h) => <th key={h}>{t(h)}</th>)}</tr></thead>
            <tbody>{q.data?.items.map((o) => (
              <tr key={o.id} className="border-t border-slate-100">
                <td className="px-3 py-2 font-medium">{o.name}</td>
                <td className="px-3 py-2"><span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${o.status === "active" ? "bg-green-100 text-green-700" : "bg-red-100 text-red-700"}`}>{t(`adm.status.${o.status}`)}</span></td>
                <td className="px-3 py-2">{o.users}</td><td className="px-3 py-2">{o.vehicles}</td><td className="px-3 py-2">{o.devices}</td>
                <td className="px-3 py-2">{o.last_device_seen ? formatDateTime(o.last_device_seen) : "—"}</td>
                <td className="px-3 py-2"><button className={btnGhost} onClick={() => confirm(t(o.status === "active" ? "adm.block_confirm" : "adm.unblock_confirm")) && toggle.mutate(o)}>
                  {t(o.status === "active" ? "adm.block" : "adm.unblock")}</button></td>
              </tr>))}</tbody>
          </table>
        </div>
      </QueryState>
      {adding && <NewOrg onClose={() => setAdding(false)} />}
    </section>
  );
}

function Devices() {
  const [qs, setQs] = useState("");
  const q = useQuery({ queryKey: ["admin-devices", qs], queryFn: () => api<{ total: number; items: AdminDevice[] }>(`/admin/devices?page_size=100${qs ? `&q=${encodeURIComponent(qs)}` : ""}`) });
  return (
    <section className="space-y-3">
      <input className={`${inputCls} max-w-xs`} placeholder="IMEI" aria-label="IMEI" value={qs} onChange={(e) => setQs(e.target.value.replace(/\D/g, ""))} />
      <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm" aria-label={t("adm.tab.devices")}>
            <thead><tr>{["dev.imei", "adm.org_name", "dev.protocol", "dev.vehicle", "dev.last_seen"].map((h) => <th key={h}>{t(h)}</th>)}</tr></thead>
            <tbody>{q.data?.items.map((d) => (
              <tr key={d.id} className="border-t border-slate-100"><td className="px-3 py-2 font-mono">{d.imei}</td><td className="px-3 py-2">{d.organization}</td><td className="px-3 py-2">{d.protocol ?? "—"}</td>
                <td className="px-3 py-2">{d.attached ? "✓" : t("dev.no_vehicle")}</td><td className="px-3 py-2">{d.last_seen_at ? formatDateTime(d.last_seen_at) : t("dev.never")}</td></tr>))}</tbody>
          </table>
        </div>
        <p className="text-xs text-slate-500">{t("common.of")}: {q.data?.total ?? 0}</p>
      </QueryState>
    </section>
  );
}

function System() {
  const q = useQuery({ queryKey: ["admin-system"], queryFn: () => api<SystemInfo>("/admin/system"), refetchInterval: 15_000 });
  const d = q.data;
  const kpi = (label: string, v: string | number) => <div className="rounded-xl border border-slate-200 bg-white p-3"><div className="text-xs text-slate-500">{label}</div><div className="mt-1 text-lg font-semibold text-brand-900">{v}</div></div>;
  return (
    <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
      {d && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {kpi(t("adm.tab.orgs"), `${d.organizations} (${d.organizations_blocked} ${t("adm.status.blocked").toLowerCase()})`)}{kpi(t("adm.users"), d.users)}{kpi(t("adm.vehicles"), d.vehicles)}
            {kpi(t("adm.devices"), `${d.devices_online_5m} / ${d.devices}`)}{kpi(t("adm.points24"), d.gps_points_24h)}{kpi(t("adm.db"), d.database)}{kpi(t("adm.bus"), d.live_bus)}{kpi(t("adm.env"), d.env)}
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
            <div className="mb-1 font-semibold text-brand-900">{t("adm.protocols")}</div>
            <div className="flex flex-wrap gap-2">{d.protocols_enabled.map((p) => <span key={p} className="rounded-full bg-brand-50 px-2.5 py-0.5 text-xs text-brand-600">{p}</span>)}</div>
            <div className="mb-1 mt-3 font-semibold text-brand-900">{t("adm.packets24")}</div>
            <div className="flex flex-wrap gap-2">{Object.entries(d.packets_24h).map(([k, n]) => <span key={k} className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs">{k}: {n}</span>)}
              {Object.keys(d.packets_24h).length === 0 && <span className="text-slate-500">—</span>}</div>
          </div>
          <p className="text-xs text-slate-500">{d.note}</p>
        </div>)}
    </QueryState>
  );
}

export default function AdminPage() {
  const [tab, setTab] = useState<"orgs" | "devices" | "system">("orgs");
  return (
    <div className="space-y-4">
      <h1 className="flex items-center gap-2"><Icon name="geofences" size={22} />{t("adm.title")}</h1>
      <div role="tablist" className="flex gap-2 border-b border-slate-200">
        {(["orgs", "devices", "system"] as const).map((x) => (
          <button key={x} role="tab" aria-selected={tab === x} onClick={() => setTab(x)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === x ? "border-brand-600 font-medium text-brand-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>{t(`adm.tab.${x}`)}</button>))}
      </div>
      {tab === "orgs" ? <Orgs /> : tab === "devices" ? <Devices /> : <System />}
    </div>
  );
}

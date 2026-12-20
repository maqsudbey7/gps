import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, Modal, Pagination, QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { formatDateTime } from "../lib/format";
import { nullIfEmpty, useDebounced } from "../lib/hooks";
import type { Device, Diagnostics, Page, Sim, Vehicle } from "../lib/types";

const PROTOCOLS = ["teltonika", "concox", "queclink", "sinotrack", "other"];

function ConnBadge({ s }: { s: string }) {
  const c = s === "online" ? "bg-green-100 text-green-700" : s === "stale" ? "bg-amber-100 text-amber-700" : "bg-slate-200 text-slate-600";
  return <span className={`rounded-full px-2 py-0.5 text-xs ${c}`}>{t(`conn.${s}`)}</span>;
}

const schema = z.object({
  imei: z.string().refine((v) => /^\d{15}$/.test(v.replace(/\s+/g, "")), t("dev.imei_invalid")),
  model: z.string().optional(), manufacturer: z.string().optional(), protocol: z.string().optional(), firmware: z.string().optional(),
  sim_card_id: z.string().optional(),
  config: z.string().optional().refine((v) => {
    if (!v || !v.trim()) return true;
    try { const j = JSON.parse(v); return typeof j === "object" && j !== null && !Array.isArray(j); } catch { return false; }
  }, t("dev.config_invalid")),
});
type Form = z.infer<typeof schema>;

function DeviceForm({ device, onClose }: { device?: Device; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const sims = useQuery({ queryKey: ["sims", "free"], queryFn: () => api<Page<Sim>>("/sim-cards?free=true&page_size=100") });
  const { register, handleSubmit, formState: { errors } } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: { imei: device?.imei ?? "", model: device?.model ?? "", manufacturer: device?.manufacturer ?? "",
      protocol: device?.protocol ?? "", firmware: device?.firmware ?? "", sim_card_id: device?.sim_card_id ?? "",
      config: device && Object.keys(device.config).length ? JSON.stringify(device.config, null, 2) : "" },
  });
  const save = useMutation({
    mutationFn: (v: Form) => {
      const common = { model: nullIfEmpty(v.model), manufacturer: nullIfEmpty(v.manufacturer), protocol: nullIfEmpty(v.protocol),
        firmware: nullIfEmpty(v.firmware), sim_card_id: nullIfEmpty(v.sim_card_id), config: v.config?.trim() ? JSON.parse(v.config) : {} };
      return device ? api(`/devices/${device.id}`, { method: "PATCH", body: JSON.stringify(common) })
                    : api("/devices", { method: "POST", body: JSON.stringify({ ...common, imei: v.imei.replace(/\s+/g, "") }) });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["devices"] }); qc.invalidateQueries({ queryKey: ["sims"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <Modal title={device ? t("dev.edit") : t("dev.new")} onClose={onClose}>
      <form onSubmit={handleSubmit((v) => save.mutate(v))} noValidate className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><Field label={t("dev.imei")} error={errors.imei?.message}><input inputMode="numeric" disabled={!!device} className={inputCls} {...register("imei")} /></Field></div>
        <Field label={t("dev.model")}><input className={inputCls} {...register("model")} /></Field>
        <Field label={t("dev.manufacturer")}><input className={inputCls} {...register("manufacturer")} /></Field>
        <Field label={t("dev.protocol")}>
          <select className={inputCls} {...register("protocol")}>
            <option value="">—</option>
            {PROTOCOLS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </Field>
        <Field label={t("dev.firmware")}><input className={inputCls} {...register("firmware")} /></Field>
        <div className="col-span-2">
          <Field label={t("dev.sim")}>
            <select className={inputCls} {...register("sim_card_id")}>
              <option value="">{t("dev.pick_sim")}</option>
              {device?.sim_card_id && <option value={device.sim_card_id}>{device.sim_phone}</option>}
              {sims.data?.items.map((s) => <option key={s.id} value={s.id}>{s.phone}</option>)}
            </select>
          </Field>
        </div>
        <div className="col-span-2"><Field label={t("dev.config")} error={errors.config?.message}><textarea rows={3} className={`${inputCls} font-mono`} {...register("config")} /></Field></div>
        <div className="col-span-2 flex justify-end gap-2 pt-2">
          <button type="button" className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
          <button className={btnPrimary} disabled={save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</button>
        </div>
      </form>
    </Modal>
  );
}

function AttachModal({ device, onClose }: { device: Device; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [vid, setVid] = useState("");
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const attach = useMutation({
    mutationFn: () => api(`/devices/${device.id}/attach`, { method: "POST", body: JSON.stringify({ vehicle_id: vid }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["devices"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <Modal title={t("dev.attach_title")} onClose={onClose}>
      <Field label={t("dev.vehicle")}>
        <select className={inputCls} value={vid} onChange={(e) => setVid(e.target.value)}>
          <option value="">{t("d.pick_vehicle")}</option>
          {vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}{v.name ? ` — ${v.name}` : ""}</option>)}
        </select>
      </Field>
      <div className="flex justify-end gap-2 pt-4">
        <button className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
        <button className={btnPrimary} disabled={!vid || attach.isPending} onClick={() => attach.mutate()}>{t("common.save")}</button>
      </div>
    </Modal>
  );
}

function DiagModal({ device, onClose }: { device: Device; onClose: () => void }) {
  const q = useQuery({ queryKey: ["diag", device.id], queryFn: () => api<Diagnostics>(`/devices/${device.id}/diagnostics`) });
  const d = q.data;
  return (
    <Modal title={`${t("dev.diag_title")}: ${device.imei}`} onClose={onClose}>
      <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
        {d && (
          <div className="space-y-3 text-sm">
            <div className="flex items-center gap-2"><ConnBadge s={d.connection_status} /><span>{t("dev.last_seen")}: {d.last_seen_at ? formatDateTime(d.last_seen_at) : t("dev.never")}</span></div>
            <div>{t("dev.coords")}: {d.last_lat != null && d.last_lon != null ? `${d.last_lat}, ${d.last_lon}` : "—"}</div>
            {!d.protocol_verified && <p className="rounded-lg bg-amber-50 px-3 py-2 text-amber-800">{t("dev.protocol_unverified")}</p>}
            {!d.has_packet_data ? <p className="text-slate-500">{t("dev.no_packets")}</p> : (
              <>
                <div><div className="font-medium">{t("dev.packets24")}</div>
                  <ul>{Object.entries(d.packets_24h).map(([k, v]) => <li key={k}>{k}: {v}</li>)}</ul></div>
                <div><div className="font-medium">{t("dev.recent")}</div>
                  <ul className="space-y-1">{d.recent_packets.map((p, i) => <li key={i} className="break-all font-mono text-xs">{formatDateTime(p.received_at)} · {p.result} · {p.payload_hex}</li>)}</ul></div>
              </>
            )}
          </div>
        )}
      </QueryState>
    </Modal>
  );
}

export default function DevicesPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [conn, setConn] = useState("");
  const [archived, setArchived] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Device | "new" | null>(null);
  const [attaching, setAttaching] = useState<Device | null>(null);
  const [diag, setDiag] = useState<Device | null>(null);
  const q = useDebounced(search);
  const pageSize = 20;
  const list = useQuery({
    queryKey: ["devices", { q, conn, archived, page }],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(page), page_size: String(pageSize), archived: String(archived) });
      if (q) p.set("q", q);
      if (conn) p.set("connection", conn);
      return api<Page<Device>>(`/devices?${p}`);
    },
  });
  const act = useMutation({
    mutationFn: ({ d, kind }: { d: Device; kind: "archive" | "restore" | "detach" }) =>
      kind === "archive" ? api(`/devices/${d.id}`, { method: "DELETE" }) : api(`/devices/${d.id}/${kind}`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["devices"] }); qc.invalidateQueries({ queryKey: ["sims"] }); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const canWrite = can("devices.write");
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold text-brand-900">{t("dev.title")}</h1>
        <input aria-label={t("common.search")} placeholder={t("common.search")} className={`${inputCls} !mt-0 w-56`} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <select aria-label={t("dev.connection")} className={`${inputCls} !mt-0 w-40`} value={conn} onChange={(e) => { setConn(e.target.value); setPage(1); }}>
          <option value="">{t("common.all")}</option>
          {["online", "stale", "offline"].map((s) => <option key={s} value={s}>{t(`conn.${s}`)}</option>)}
        </select>
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={archived} onChange={(e) => { setArchived(e.target.checked); setPage(1); }} />{t("common.archived")}</label>
        {canWrite && <button className={btnPrimary} onClick={() => setEditing("new")}>{t("common.add")}</button>}
      </div>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.items.length === 0} refetch={list.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500"><tr>
              {["dev.imei", "dev.model", "dev.protocol", "dev.sim", "dev.vehicle", "dev.connection", "dev.last_seen", "common.actions"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}
            </tr></thead>
            <tbody>
              {list.data?.items.map((d) => (
                <tr key={d.id} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-mono font-medium">{d.imei}</td>
                  <td className="px-3 py-2">{[d.manufacturer, d.model].filter(Boolean).join(" ") || "—"}</td>
                  <td className="px-3 py-2">{d.protocol ?? "—"}</td>
                  <td className="px-3 py-2">{d.sim_phone ?? t("dev.no_sim")}</td>
                  <td className="px-3 py-2">{d.vehicle_plate ?? t("dev.no_vehicle")}</td>
                  <td className="px-3 py-2"><ConnBadge s={d.connection_status} /></td>
                  <td className="px-3 py-2">{d.last_seen_at ? formatDateTime(d.last_seen_at) : t("dev.never")}</td>
                  <td className="space-x-2 whitespace-nowrap px-3 py-2">
                    <button className={btnGhost} onClick={() => setDiag(d)}>{t("dev.diag")}</button>
                    {canWrite && !archived && <button className={btnGhost} onClick={() => setEditing(d)}>{t("common.edit")}</button>}
                    {canWrite && !archived && (d.vehicle_id
                      ? <button className={btnGhost} onClick={() => act.mutate({ d, kind: "detach" })}>{t("dev.detach")}</button>
                      : <button className={btnGhost} onClick={() => setAttaching(d)}>{t("dev.attach")}</button>)}
                    {canWrite && !archived && <button className={btnGhost} onClick={() => confirm(t("common.confirm_archive")) && act.mutate({ d, kind: "archive" })}>{t("common.archive")}</button>}
                    {canWrite && archived && <button className={btnGhost} onClick={() => act.mutate({ d, kind: "restore" })}>{t("common.restore")}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage} />
      </QueryState>
      {editing && <DeviceForm device={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
      {attaching && <AttachModal device={attaching} onClose={() => setAttaching(null)} />}
      {diag && <DiagModal device={diag} onClose={() => setDiag(null)} />}
    </div>
  );
}

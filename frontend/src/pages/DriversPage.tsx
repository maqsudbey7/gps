import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, Modal, Pagination, QueryState, StatusBadge, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { nullIfEmpty, useDebounced } from "../lib/hooks";
import type { Driver, Page, Vehicle } from "../lib/types";

const schema = z.object({
  first_name: z.string().trim().min(1, t("common.required")),
  last_name: z.string().trim().min(1, t("common.required")),
  phone: z.string().optional().refine((v) => !v || /^\+?\d{9,15}$/.test(v.replace(/[\s\-()]/g, "")), t("d.phone_invalid")),
  license_number: z.string().optional(), license_expires_on: z.string().optional(),
  status: z.enum(["active", "on_leave", "inactive"]), note: z.string().optional(),
});
type Form = z.infer<typeof schema>;

function DriverForm({ driver, onClose }: { driver?: Driver; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { register, handleSubmit, formState: { errors } } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: { first_name: driver?.first_name ?? "", last_name: driver?.last_name ?? "", phone: driver?.phone ?? "",
      license_number: driver?.license_number ?? "", license_expires_on: driver?.license_expires_on ?? "",
      status: (driver?.status as Form["status"]) ?? "active", note: driver?.note ?? "" },
  });
  const [shiftOn, setShiftOn] = useState(!!driver?.shift);
  const [days, setDays] = useState<number[]>(driver?.shift?.days ?? [0, 1, 2, 3, 4]);
  const [from, setFrom] = useState(driver?.shift?.from ?? "08:00");
  const [to, setTo] = useState(driver?.shift?.to ?? "18:00");
  const shiftErr = shiftOn && days.length === 0 ? t("common.required") : undefined;
  const save = useMutation({
    mutationFn: (v: Form) => {
      const body = { ...v, shift: shiftOn ? { days, from, to } : null, phone: nullIfEmpty(v.phone), license_number: nullIfEmpty(v.license_number),
        license_expires_on: nullIfEmpty(v.license_expires_on), note: nullIfEmpty(v.note) };
      return driver ? api(`/drivers/${driver.id}`, { method: "PATCH", body: JSON.stringify(body) })
                    : api("/drivers", { method: "POST", body: JSON.stringify(body) });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["drivers"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <Modal title={driver ? t("d.edit") : t("d.new")} onClose={onClose}>
      <form onSubmit={handleSubmit((v) => { if (!shiftErr) save.mutate(v); })} noValidate className="grid grid-cols-2 gap-3">
        <Field label={t("d.first")} error={errors.first_name?.message}><input className={inputCls} {...register("first_name")} /></Field>
        <Field label={t("d.last")} error={errors.last_name?.message}><input className={inputCls} {...register("last_name")} /></Field>
        <Field label={t("d.phone")} error={errors.phone?.message}><input className={inputCls} {...register("phone")} /></Field>
        <Field label={t("common.status")}>
          <select className={inputCls} {...register("status")}>
            {["active", "on_leave", "inactive"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </Field>
        <Field label={t("d.license")}><input className={inputCls} {...register("license_number")} /></Field>
        <Field label={t("d.license_exp")}><input type="date" className={inputCls} {...register("license_expires_on")} /></Field>
        <fieldset className="col-span-2 space-y-2 rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium">{t("d.shift")}</legend>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={shiftOn} onChange={(e) => setShiftOn(e.target.checked)} />{t("d.shift_on")}</label>
          <p className="text-xs text-slate-500">{t("d.shift_hint")}</p>
          {shiftOn && (
            <div className="space-y-2">
              <div className="flex flex-wrap gap-3" role="group" aria-label={t("d.shift_days")}>{[0, 1, 2, 3, 4, 5, 6].map((d) => (
                <label key={d} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={days.includes(d)}
                  onChange={() => setDays((x) => (x.includes(d) ? x.filter((y) => y !== d) : [...x, d].sort()))} />{t(`gf.day.${d}`)}</label>))}</div>
              {shiftErr && <span role="alert" className="text-xs text-red-600">{shiftErr}</span>}
              <div className="flex gap-3">
                <label className="text-sm">{t("gf.from")}<input type="time" className={inputCls} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
                <label className="text-sm">{t("gf.to")}<input type="time" className={inputCls} value={to} onChange={(e) => setTo(e.target.value)} /></label>
              </div>
            </div>)}
        </fieldset>
        <div className="col-span-2"><Field label={t("common.note")}><textarea rows={2} className={inputCls} {...register("note")} /></Field></div>
        <div className="col-span-2 flex justify-end gap-2 pt-2">
          <button type="button" className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
          <button className={btnPrimary} disabled={save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</button>
        </div>
      </form>
    </Modal>
  );
}

function AssignModal({ driver, onClose }: { driver: Driver; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [vid, setVid] = useState("");
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const assign = useMutation({
    mutationFn: () => api(`/drivers/${driver.id}/assign`, { method: "POST", body: JSON.stringify({ vehicle_id: vid }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["drivers"] }); qc.invalidateQueries({ queryKey: ["vehicles"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <Modal title={t("d.assign")} onClose={onClose}>
      <Field label={t("d.vehicle")}>
        <select className={inputCls} value={vid} onChange={(e) => setVid(e.target.value)}>
          <option value="">{t("d.pick_vehicle")}</option>
          {vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}{v.name ? ` — ${v.name}` : ""}</option>)}
        </select>
      </Field>
      <div className="flex justify-end gap-2 pt-4">
        <button className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
        <button className={btnPrimary} disabled={!vid || assign.isPending} onClick={() => assign.mutate()}>{t("common.save")}</button>
      </div>
    </Modal>
  );
}

export default function DriversPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Driver | "new" | null>(null);
  const [assigning, setAssigning] = useState<Driver | null>(null);
  const q = useDebounced(search);
  const pageSize = 20;
  const list = useQuery({
    queryKey: ["drivers", { q, archived, page }],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(page), page_size: String(pageSize), archived: String(archived) });
      if (q) p.set("q", q);
      return api<Page<Driver>>(`/drivers?${p}`);
    },
  });
  const act = useMutation({
    mutationFn: ({ d, kind }: { d: Driver; kind: "archive" | "restore" | "unassign" }) =>
      kind === "archive" ? api(`/drivers/${d.id}`, { method: "DELETE" }) : api(`/drivers/${d.id}/${kind}`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["drivers"] }); qc.invalidateQueries({ queryKey: ["vehicles"] }); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const canWrite = can("drivers.write");
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold text-brand-900">{t("d.title")}</h1>
        <input aria-label={t("common.search")} placeholder={t("common.search")} className={`${inputCls} !mt-0 w-56`} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={archived} onChange={(e) => { setArchived(e.target.checked); setPage(1); }} />{t("common.archived")}</label>
        {canWrite && <button className={btnPrimary} onClick={() => setEditing("new")}>{t("common.add")}</button>}
      </div>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.items.length === 0} refetch={list.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500"><tr>
              {["d.last", "d.first", "d.phone", "d.license", "d.license_exp", "d.shift", "d.vehicle", "common.status", "common.actions"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}
            </tr></thead>
            <tbody>
              {list.data?.items.map((d) => (
                <tr key={d.id} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-medium">{d.last_name}</td>
                  <td className="px-3 py-2">{d.first_name}</td>
                  <td className="px-3 py-2">{d.phone ?? "—"}</td>
                  <td className="px-3 py-2">{d.license_number ?? "—"}</td>
                  <td className="px-3 py-2">{d.license_expires_on ? formatDate(d.license_expires_on) : "—"}</td>
                  <td className="px-3 py-2">{d.shift ? `${d.shift.from}–${d.shift.to}` : "—"}</td>
                  <td className="px-3 py-2">{d.vehicle_plate ?? t("d.none")}</td>
                  <td className="px-3 py-2"><StatusBadge status={d.status} /></td>
                  <td className="space-x-2 whitespace-nowrap px-3 py-2">
                    {canWrite && !archived && <button className={btnGhost} onClick={() => setEditing(d)}>{t("common.edit")}</button>}
                    {canWrite && !archived && (d.vehicle_id
                      ? <button className={btnGhost} onClick={() => act.mutate({ d, kind: "unassign" })}>{t("d.unassign")}</button>
                      : <button className={btnGhost} onClick={() => setAssigning(d)}>{t("d.assign")}</button>)}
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
      {editing && <DriverForm driver={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
      {assigning && <AssignModal driver={assigning} onClose={() => setAssigning(null)} />}
    </div>
  );
}

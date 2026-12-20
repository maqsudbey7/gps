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
import type { Page, Sim } from "../lib/types";

const schema = z.object({
  phone: z.string().refine((v) => /^\+?\d{9,15}$/.test(v.replace(/[\s\-()]/g, "")), t("sim.phone_invalid")),
  iccid: z.string().optional().refine((v) => !v || /^\d{18,20}$/.test(v.replace(/\s+/g, "")), t("sim.iccid_invalid")),
  operator: z.string().optional(), tariff: z.string().optional(),
  status: z.enum(["active", "suspended", "inactive"]),
  activated_on: z.string().optional(), expires_on: z.string().optional(), note: z.string().optional(),
}).refine((v) => !v.activated_on || !v.expires_on || v.expires_on >= v.activated_on, {
  path: ["expires_on"], message: "Muddat aktivatsiya sanasidan oldin bo'lmasligi kerak",
});
type Form = z.infer<typeof schema>;

function SimForm({ sim, onClose }: { sim?: Sim; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { register, handleSubmit, formState: { errors } } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: { phone: sim?.phone ?? "", iccid: sim?.iccid ?? "", operator: sim?.operator ?? "", tariff: sim?.tariff ?? "",
      status: (sim?.status as Form["status"]) ?? "active", activated_on: sim?.activated_on ?? "", expires_on: sim?.expires_on ?? "", note: sim?.note ?? "" },
  });
  const save = useMutation({
    mutationFn: (v: Form) => {
      const body = { phone: v.phone, iccid: nullIfEmpty(v.iccid), operator: nullIfEmpty(v.operator), tariff: nullIfEmpty(v.tariff),
        status: v.status, activated_on: nullIfEmpty(v.activated_on), expires_on: nullIfEmpty(v.expires_on), note: nullIfEmpty(v.note) };
      return sim ? api(`/sim-cards/${sim.id}`, { method: "PATCH", body: JSON.stringify(body) })
                 : api("/sim-cards", { method: "POST", body: JSON.stringify(body) });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["sims"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <Modal title={sim ? t("sim.edit") : t("sim.new")} onClose={onClose}>
      <form onSubmit={handleSubmit((v) => save.mutate(v))} noValidate className="grid grid-cols-2 gap-3">
        <Field label={t("sim.phone")} error={errors.phone?.message}><input className={inputCls} {...register("phone")} /></Field>
        <Field label={t("sim.iccid")} error={errors.iccid?.message}><input className={inputCls} {...register("iccid")} /></Field>
        <Field label={t("sim.operator")}><input className={inputCls} {...register("operator")} /></Field>
        <Field label={t("sim.tariff")}><input className={inputCls} {...register("tariff")} /></Field>
        <Field label={t("sim.activated")}><input type="date" className={inputCls} {...register("activated_on")} /></Field>
        <Field label={t("sim.expires")} error={errors.expires_on?.message}><input type="date" className={inputCls} {...register("expires_on")} /></Field>
        <Field label={t("common.status")}>
          <select className={inputCls} {...register("status")}>
            {["active", "suspended", "inactive"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </Field>
        <div className="col-span-2"><Field label={t("common.note")}><textarea rows={2} className={inputCls} {...register("note")} /></Field></div>
        <div className="col-span-2 flex justify-end gap-2 pt-2">
          <button type="button" className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
          <button className={btnPrimary} disabled={save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</button>
        </div>
      </form>
    </Modal>
  );
}

export default function SimCardsPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [free, setFree] = useState(false);
  const [archived, setArchived] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Sim | "new" | null>(null);
  const q = useDebounced(search);
  const pageSize = 20;
  const list = useQuery({
    queryKey: ["sims", { q, free, archived, page }],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(page), page_size: String(pageSize), archived: String(archived) });
      if (q) p.set("q", q);
      if (free) p.set("free", "true");
      return api<Page<Sim>>(`/sim-cards?${p}`);
    },
  });
  const act = useMutation({
    mutationFn: ({ s, restore }: { s: Sim; restore: boolean }) =>
      restore ? api(`/sim-cards/${s.id}/restore`, { method: "POST" }) : api(`/sim-cards/${s.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["sims"] }); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const canWrite = can("sim_cards.write");
  const expired = (d: string | null) => !!d && new Date(d).getTime() < Date.now();
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold text-brand-900">{t("sim.title")}</h1>
        <input aria-label={t("common.search")} placeholder={t("common.search")} className={`${inputCls} !mt-0 w-56`} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={free} onChange={(e) => { setFree(e.target.checked); setPage(1); }} />{t("sim.free")}</label>
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={archived} onChange={(e) => { setArchived(e.target.checked); setPage(1); }} />{t("common.archived")}</label>
        {canWrite && <button className={btnPrimary} onClick={() => setEditing("new")}>{t("common.add")}</button>}
      </div>
      <p className="mb-4 text-xs text-slate-500">{t("sim.balance_note")}</p>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.items.length === 0} refetch={list.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500"><tr>
              {["sim.phone", "sim.iccid", "sim.operator", "sim.tariff", "sim.expires", "sim.device", "common.status", "common.actions"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}
            </tr></thead>
            <tbody>
              {list.data?.items.map((s) => (
                <tr key={s.id} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-medium">{s.phone}</td>
                  <td className="px-3 py-2">{s.iccid ?? "—"}</td>
                  <td className="px-3 py-2">{s.operator ?? "—"}</td>
                  <td className="px-3 py-2">{s.tariff ?? "—"}</td>
                  <td className="px-3 py-2">
                    {s.expires_on ? formatDate(s.expires_on) : "—"}
                    {expired(s.expires_on) && <span className="ml-2 rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-700">{t("doc.expired")}</span>}
                  </td>
                  <td className="px-3 py-2">{s.device_imei ?? "—"}</td>
                  <td className="px-3 py-2"><StatusBadge status={s.status} /></td>
                  <td className="space-x-2 whitespace-nowrap px-3 py-2">
                    {canWrite && !archived && <button className={btnGhost} onClick={() => setEditing(s)}>{t("common.edit")}</button>}
                    {canWrite && !archived && <button className={btnGhost} onClick={() => confirm(t("common.confirm_archive")) && act.mutate({ s, restore: false })}>{t("common.archive")}</button>}
                    {canWrite && archived && <button className={btnGhost} onClick={() => act.mutate({ s, restore: true })}>{t("common.restore")}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage} />
      </QueryState>
      {editing && <SimForm sim={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

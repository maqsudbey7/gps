import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router-dom";
import { z } from "zod";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, QueryState, StatusBadge, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { nullIfEmpty, numOrNull } from "../lib/hooks";
import type { Maint, VDoc, Vehicle } from "../lib/types";

function expiryBadge(d: string | null) {
  if (!d) return null;
  const days = Math.floor((new Date(d).getTime() - Date.now()) / 86_400_000);
  if (days < 0) return <span className="ml-2 rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-700">{t("doc.expired")}</span>;
  if (days <= 30) return <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-700">{t("doc.soon")}</span>;
  return null;
}

const docSchema = z.object({
  doc_type: z.enum(["passport", "insurance", "inspection", "other"]),
  number: z.string().optional(), issued_on: z.string().optional(), expires_on: z.string().optional(),
}).refine((v) => !v.issued_on || !v.expires_on || v.expires_on >= v.issued_on, {
  path: ["expires_on"], message: "Muddat berilgan sanadan oldin bo'lmasligi kerak",
});
type DocForm = z.infer<typeof docSchema>;

function Documents({ vid, canWrite }: { vid: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["vdocs", vid], queryFn: () => api<VDoc[]>(`/vehicles/${vid}/documents`) });
  const { register, handleSubmit, reset, formState: { errors } } = useForm<DocForm>({ resolver: zodResolver(docSchema), defaultValues: { doc_type: "insurance" } });
  const onErr = (e: unknown) => toast(e instanceof ApiError ? e.message : t("common.error"), "err");
  const add = useMutation({
    mutationFn: (v: DocForm) => api(`/vehicles/${vid}/documents`, { method: "POST", body: JSON.stringify({
      doc_type: v.doc_type, number: nullIfEmpty(v.number), issued_on: nullIfEmpty(v.issued_on), expires_on: nullIfEmpty(v.expires_on) }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["vdocs", vid] }); reset(); toast(t("common.saved")); },
    onError: onErr,
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/vehicles/${vid}/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["vdocs", vid] }),
    onError: onErr,
  });
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="mb-3 font-semibold text-brand-900">{t("v.documents")}</h2>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.length === 0} refetch={list.refetch}>
        <ul className="divide-y divide-slate-100 text-sm">
          {list.data?.map((d) => (
            <li key={d.id} className="flex items-center justify-between py-2">
              <span>{t(`doc.${d.doc_type}`)}{d.number && ` · ${d.number}`}{d.expires_on && ` · ${formatDate(d.expires_on)}`}{expiryBadge(d.expires_on)}</span>
              {canWrite && <button className={btnGhost} onClick={() => confirm(`${t("common.delete")}?`) && del.mutate(d.id)}>{t("common.delete")}</button>}
            </li>
          ))}
        </ul>
      </QueryState>
      {canWrite && (
        <form onSubmit={handleSubmit((v) => add.mutate(v))} noValidate className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4">
          <Field label={t("doc.type")}>
            <select className={inputCls} {...register("doc_type")}>
              {["passport", "insurance", "inspection", "other"].map((k) => <option key={k} value={k}>{t(`doc.${k}`)}</option>)}
            </select>
          </Field>
          <Field label={t("doc.number")}><input className={inputCls} {...register("number")} /></Field>
          <Field label={t("doc.issued")}><input type="date" className={inputCls} {...register("issued_on")} /></Field>
          <Field label={t("doc.expires")} error={errors.expires_on?.message}><input type="date" className={inputCls} {...register("expires_on")} /></Field>
          <div className="col-span-2 text-right"><button className={btnPrimary} disabled={add.isPending}>{t("common.add")}</button></div>
        </form>
      )}
    </section>
  );
}

const mSchema = z.object({
  kind: z.enum(["service", "repair"]),
  performed_on: z.string().min(1, t("common.required")),
  odometer_km: z.string().optional().refine((v) => !v || Number(v) >= 0, t("v.num_invalid")),
  description: z.string().trim().min(1, t("common.required")),
  cost: z.string().optional().refine((v) => !v || Number(v) >= 0, t("v.num_invalid")),
});
type MForm = z.infer<typeof mSchema>;

function Maintenance({ vid, canWrite }: { vid: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["vmaint", vid], queryFn: () => api<Maint[]>(`/vehicles/${vid}/maintenance`) });
  const { register, handleSubmit, reset, formState: { errors } } = useForm<MForm>({ resolver: zodResolver(mSchema), defaultValues: { kind: "service" } });
  const add = useMutation({
    mutationFn: (v: MForm) => api(`/vehicles/${vid}/maintenance`, { method: "POST", body: JSON.stringify({
      kind: v.kind, performed_on: v.performed_on, description: v.description, odometer_km: numOrNull(v.odometer_km), cost: numOrNull(v.cost) }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["vmaint", vid] }); reset(); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="mb-3 font-semibold text-brand-900">{t("v.maintenance")}</h2>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.length === 0} refetch={list.refetch}>
        <ul className="divide-y divide-slate-100 text-sm">
          {list.data?.map((m) => (
            <li key={m.id} className="py-2">
              {formatDate(m.performed_on)} · {t(`m.${m.kind}`)} · {m.description}{m.cost != null && ` · ${m.cost.toLocaleString("ru-RU")} so'm`}
            </li>
          ))}
        </ul>
      </QueryState>
      {canWrite && (
        <form onSubmit={handleSubmit((v) => add.mutate(v))} noValidate className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4">
          <Field label={t("m.kind")}>
            <select className={inputCls} {...register("kind")}><option value="service">{t("m.service")}</option><option value="repair">{t("m.repair")}</option></select>
          </Field>
          <Field label={t("m.date")} error={errors.performed_on?.message}><input type="date" className={inputCls} {...register("performed_on")} /></Field>
          <Field label={t("v.odometer")} error={errors.odometer_km?.message}><input inputMode="decimal" className={inputCls} {...register("odometer_km")} /></Field>
          <Field label={t("m.cost")} error={errors.cost?.message}><input inputMode="decimal" className={inputCls} {...register("cost")} /></Field>
          <div className="col-span-2"><Field label={t("m.desc")} error={errors.description?.message}><input className={inputCls} {...register("description")} /></Field></div>
          <div className="col-span-2 text-right"><button className={btnPrimary} disabled={add.isPending}>{t("common.add")}</button></div>
        </form>
      )}
    </section>
  );
}

export default function VehicleDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["vehicle", id], queryFn: () => api<Vehicle>(`/vehicles/${id}`) });
  const canWrite = can("vehicles.write");
  return (
    <div className="space-y-4">
      <Link to="/vehicles" className="text-sm text-brand-600 hover:underline">← {t("v.back")}</Link>
      <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
        {q.data && (
          <>
            <div className="flex items-center gap-3">
              <h1 className="text-xl font-semibold text-brand-900">{q.data.plate_number}</h1>
              <StatusBadge status={q.data.status} />
              <span className="text-sm text-slate-500">{[q.data.brand, q.data.model, q.data.year].filter(Boolean).join(" ")}</span>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Documents vid={id} canWrite={canWrite && !q.data.archived_at} />
              <Maintenance vid={id} canWrite={canWrite && !q.data.archived_at} />
            </div>
          </>
        )}
      </QueryState>
    </div>
  );
}

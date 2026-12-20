import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, Modal, Pagination, QueryState, StatusBadge, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import Icon from "../components/Icon";
import { nullIfEmpty, numOrNull, useDebounced } from "../lib/hooks";
import type { Page, Vehicle } from "../lib/types";

const schema = z.object({
  plate_number: z.string().trim().min(3, t("v.plate_short")),
  name: z.string().optional(), brand: z.string().optional(), model: z.string().optional(), vehicle_type: z.string().optional(),
  year: z.string().optional().refine((v) => !v || (Number(v) >= 1950 && Number(v) <= 2100), t("v.year_invalid")),
  vin: z.string().optional().refine((v) => !v || /^[A-HJ-NPR-Za-hj-npr-z0-9]{17}$/.test(v.trim()), t("v.vin_invalid")),
  odometer_km: z.string().optional().refine((v) => !v || Number(v) >= 0, t("v.num_invalid")),
  status: z.enum(["active", "maintenance", "inactive"]),
  note: z.string().optional(),
  fuel_type: z.string().optional(),
  tank_capacity_l: z.string().optional().refine((v) => !v || Number(v) > 0, t("v.num_invalid")),
});
type Form = z.infer<typeof schema>;

function VehicleForm({ vehicle, onClose }: { vehicle?: Vehicle; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { can } = useAuth();
  const withDevice = !vehicle && can("devices.write");
  const [imei, setImei] = useState("");
  const [protocol, setProtocol] = useState("teltonika");
  const [fuelIo, setFuelIo] = useState("");
  const imeiClean = imei.replace(/\s+/g, "");
  const imeiErr = withDevice && imeiClean !== "" && !/^\d{15}$/.test(imeiClean) ? t("dev.imei_invalid") : undefined;
  const ioErr = fuelIo.trim() !== "" && !/^io_\d{1,5}$/.test(fuelIo.trim()) ? t("fuel.source_invalid") : undefined;
  const { register, handleSubmit, formState: { errors } } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: {
      plate_number: vehicle?.plate_number ?? "", name: vehicle?.name ?? "", brand: vehicle?.brand ?? "", model: vehicle?.model ?? "",
      vehicle_type: vehicle?.vehicle_type ?? "", year: vehicle?.year?.toString() ?? "", vin: vehicle?.vin ?? "",
      odometer_km: vehicle?.odometer_km?.toString() ?? "", fuel_type: vehicle?.fuel_type ?? "", tank_capacity_l: vehicle?.tank_capacity_l?.toString() ?? "", status: (vehicle?.status as Form["status"]) ?? "active", note: vehicle?.note ?? "",
    },
  });
  const save = useMutation({
    mutationFn: async (v: Form) => {
      const body = {
        plate_number: v.plate_number, name: nullIfEmpty(v.name), brand: nullIfEmpty(v.brand), model: nullIfEmpty(v.model),
        vehicle_type: nullIfEmpty(v.vehicle_type), year: numOrNull(v.year), vin: nullIfEmpty(v.vin),
        odometer_km: numOrNull(v.odometer_km), fuel_type: nullIfEmpty(v.fuel_type), tank_capacity_l: numOrNull(v.tank_capacity_l), status: v.status, note: nullIfEmpty(v.note),
      };
      if (vehicle) return api(`/vehicles/${vehicle.id}`, { method: "PATCH", body: JSON.stringify(body) });
      const created = await api<{ id: string }>("/vehicles", { method: "POST", body: JSON.stringify(body) });
      // Ixtiyoriy: qurilma (IMEI) va yoqilg'i datchigi bir qadamda
      try {
        if (withDevice && imeiClean) {
          const dev = await api<{ id: string }>("/devices", { method: "POST", body: JSON.stringify({ imei: imeiClean, protocol }) });
          await api(`/devices/${dev.id}/attach`, { method: "POST", body: JSON.stringify({ vehicle_id: created.id }) });
          if (fuelIo.trim() && can("fuel.write")) {
            await api(`/fuel/vehicles/${created.id}/sensor`, { method: "PUT", body: JSON.stringify({ source: fuelIo.trim(), tank_capacity_l: numOrNull(v.tank_capacity_l), calibration: [] }) });
          }
        }
      } catch (e) {
        qc.invalidateQueries({ queryKey: ["vehicles"] });
        throw new ApiError(0, `${t("v.device_failed")}: ${e instanceof ApiError ? e.message : t("common.error")}`);
      }
      return created;
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["vehicles"] }); qc.invalidateQueries({ queryKey: ["vehicle"] }); toast(t("common.saved")); onClose(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <Modal title={vehicle ? t("v.edit") : t("v.new")} onClose={onClose}>
      <form onSubmit={handleSubmit((v) => { if (!imeiErr && !ioErr) save.mutate(v); })} noValidate className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><Field label={t("v.plate")} error={errors.plate_number?.message}><input className={inputCls} {...register("plate_number")} /></Field></div>
        <Field label={t("v.brand")}><input className={inputCls} {...register("brand")} /></Field>
        <Field label={t("v.model")}><input className={inputCls} {...register("model")} /></Field>
        <Field label={t("v.year")} error={errors.year?.message}><input inputMode="numeric" className={inputCls} {...register("year")} /></Field>
        <Field label={t("v.type")}><input className={inputCls} {...register("vehicle_type")} /></Field>
        <div className="col-span-2"><Field label={t("v.vin")} error={errors.vin?.message}><input className={inputCls} {...register("vin")} /></Field></div>
        <h3 className="col-span-2 mt-1 flex items-center gap-2 border-t border-slate-100 pt-3 text-sm font-semibold text-brand-900"><Icon name="fuel" size={16} />{t("v.sec.fuel")}</h3>
        <Field label={t("v.fuel_type")}>
          <select className={inputCls} {...register("fuel_type")}>
            <option value="">{t("v.fuel_pick")}</option>
            {["petrol", "diesel", "methane", "propane", "electric", "hybrid"].map((f) => <option key={f} value={f}>{t(`fuel.type.${f}`)}</option>)}
          </select>
        </Field>
        <Field label={t("v.tank")} error={errors.tank_capacity_l?.message}><input inputMode="decimal" className={inputCls} {...register("tank_capacity_l")} /></Field>
        <Field label={t("v.odometer")} error={errors.odometer_km?.message}><input inputMode="decimal" className={inputCls} {...register("odometer_km")} /></Field>
        <Field label={t("common.status")}>
          <select className={inputCls} {...register("status")}>
            {["active", "maintenance", "inactive"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </Field>
        {withDevice && (
          <>
            <h3 className="col-span-2 mt-1 flex items-center gap-2 border-t border-slate-100 pt-3 text-sm font-semibold text-brand-900"><Icon name="devices" size={16} />{t("v.sec.device")}</h3>
            <p className="col-span-2 -mt-2 text-xs text-slate-500">{t("v.device_hint")}</p>
            <Field label={t("dev.imei")} error={imeiErr}><input inputMode="numeric" className={inputCls} value={imei} onChange={(e) => setImei(e.target.value)} /></Field>
            <Field label={t("dev.protocol")}>
              <select className={inputCls} value={protocol} onChange={(e) => setProtocol(e.target.value)}>
                {["teltonika", "concox", "queclink", "sinotrack"].map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </Field>
            {can("fuel.write") && <div className="col-span-2"><Field label={t("v.fuel_io")} error={ioErr}><input className={inputCls} placeholder="io_9" value={fuelIo} onChange={(e) => setFuelIo(e.target.value)} /></Field>
              <p className="mt-1 text-xs text-slate-500">{t("v.fuel_io_hint")}</p></div>}
          </>
        )}
        <div className="col-span-2"><Field label={t("common.note")}><textarea rows={2} className={inputCls} {...register("note")} /></Field></div>
        <div className="col-span-2 flex justify-end gap-2 pt-2">
          <button type="button" className={btnGhost} onClick={onClose}>{t("common.cancel")}</button>
          <button className={btnPrimary} disabled={save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</button>
        </div>
      </form>
    </Modal>
  );
}

export default function VehiclesPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [archived, setArchived] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Vehicle | "new" | null>(null);
  const q = useDebounced(search);
  const pageSize = 20;

  const list = useQuery({
    queryKey: ["vehicles", { q, status, archived, page }],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(page), page_size: String(pageSize), archived: String(archived) });
      if (q) p.set("q", q);
      if (status) p.set("status", status);
      return api<Page<Vehicle>>(`/vehicles?${p}`);
    },
  });
  const act = useMutation({
    mutationFn: ({ v, restore }: { v: Vehicle; restore: boolean }) =>
      restore ? api(`/vehicles/${v.id}/restore`, { method: "POST" }) : api(`/vehicles/${v.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["vehicles"] }); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const canWrite = can("vehicles.write");

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold text-brand-900">{t("v.title")}</h1>
        <input aria-label={t("common.search")} placeholder={t("common.search")} className={`${inputCls} !mt-0 w-56`} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <select aria-label={t("common.status")} className={`${inputCls} !mt-0 w-40`} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">{t("common.all")}</option>
          {["active", "maintenance", "inactive"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
        </select>
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={archived} onChange={(e) => { setArchived(e.target.checked); setPage(1); }} />{t("common.archived")}</label>
        {canWrite && <button className={btnPrimary} onClick={() => setEditing("new")}>{t("common.add")}</button>}
      </div>
      <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.items.length === 0} refetch={list.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500"><tr>
              {["v.plate", "v.name", "v.brand", "v.year", "v.odometer", "v.driver", "common.status", "common.actions"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}
            </tr></thead>
            <tbody>
              {list.data?.items.map((v) => (
                <tr key={v.id} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-medium"><Link className="text-brand-600 hover:underline" to={`/vehicles/${v.id}`}>{v.plate_number}</Link></td>
                  <td className="px-3 py-2">{v.name ?? "—"}</td>
                  <td className="px-3 py-2">{[v.brand, v.model].filter(Boolean).join(" ") || "—"}</td>
                  <td className="px-3 py-2">{v.year ?? "—"}</td>
                  <td className="px-3 py-2">{v.odometer_km ?? "—"}</td>
                  <td className="px-3 py-2">{v.driver_name ?? "—"}</td>
                  <td className="px-3 py-2"><StatusBadge status={v.status} /></td>
                  <td className="space-x-2 whitespace-nowrap px-3 py-2">
                    {canWrite && !archived && <button className={btnGhost} onClick={() => setEditing(v)}>{t("common.edit")}</button>}
                    {canWrite && !archived && <button className={btnGhost} onClick={() => confirm(t("common.confirm_archive")) && act.mutate({ v, restore: false })}>{t("common.archive")}</button>}
                    {canWrite && archived && <button className={btnGhost} onClick={() => act.mutate({ v, restore: true })}>{t("common.restore")}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage} />
      </QueryState>
      {editing && <VehicleForm vehicle={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

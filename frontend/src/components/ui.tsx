import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { t } from "../i18n";

export const inputCls = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100";
export const btnPrimary = "rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-500 disabled:opacity-60";
export const btnGhost = "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm transition-colors hover:bg-slate-100 disabled:opacity-50";

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-30 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-brand-900">{title}</h2>
          <button onClick={onClose} aria-label={t("common.close")} className="text-slate-500 hover:text-slate-800">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Field({ label, error, children }: { label: string; error?: string; children: ReactNode }) {
  return (
    <div>
      <label className="block text-sm font-medium">
        {label}
        {children}
      </label>
      {error && <span role="alert" className="text-xs text-red-600">{error}</span>}
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between pt-3 text-sm text-slate-600">
      <span>{t("common.of")}: {total}</span>
      <div className="flex items-center gap-2">
        <button className={btnGhost} disabled={page <= 1} onClick={() => onPage(page - 1)}>{t("common.prev")}</button>
        <span>{page} / {pages}</span>
        <button className={btnGhost} disabled={page >= pages} onClick={() => onPage(page + 1)}>{t("common.next")}</button>
      </div>
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const color = status === "active" ? "bg-green-100 text-green-700" : status === "maintenance" || status === "on_leave" ? "bg-amber-100 text-amber-700" : "bg-slate-200 text-slate-600";
  return <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${color}`}>{t(`status.${status}`)}</span>;
}

export function QueryState({ isLoading, isError, empty, refetch, children }:
  { isLoading: boolean; isError: boolean; empty: boolean; refetch: () => void; children: ReactNode }) {
  if (isLoading) return <div className="space-y-2" data-testid="skeleton">{[0, 1, 2].map((i) => <div key={i} className="h-10 animate-pulse rounded bg-slate-200" />)}</div>;
  if (isError) return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-6">
      <p className="text-red-700">{t("common.error")}</p>
      <button onClick={refetch} className="mt-3 rounded-lg bg-red-600 px-3 py-1 text-white">{t("common.retry")}</button>
    </div>
  );
  if (empty) return <p className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-slate-500">{t("common.empty")}</p>;
  return <>{children}</>;
}

type Toast = { id: number; text: string; kind: "ok" | "err" };
const ToastCtx = createContext<(text: string, kind?: "ok" | "err") => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, kind: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, text, kind }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-40 space-y-2" aria-live="polite">
        {items.map((i) => (
          <div key={i.id} role="status" className={`rounded-lg px-4 py-2 text-sm text-white shadow ${i.kind === "ok" ? "bg-green-600" : "bg-red-600"}`}>{i.text}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

import { LANGS, getLang, setLang, t, type Lang } from "../i18n";

export default function LangSwitch({ dark = false }: { dark?: boolean }) {
  const cur = getLang();
  return (
    <div role="group" aria-label={t("lang.label")} className={`inline-flex overflow-hidden rounded-lg border text-xs font-medium ${dark ? "border-white/30" : "border-slate-300"}`}>
      {LANGS.map((l) => (
        <button key={l.code} type="button" aria-pressed={cur === l.code} title={l.label} onClick={() => cur !== l.code && setLang(l.code as Lang)}
          className={`px-2.5 py-1.5 uppercase transition-colors ${cur === l.code ? (dark ? "bg-white text-brand-900" : "bg-brand-600 text-white") : (dark ? "text-white/80 hover:bg-white/10" : "text-slate-600 hover:bg-slate-100")}`}>{l.code}</button>))}
    </div>
  );
}

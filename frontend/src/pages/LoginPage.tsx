import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate } from "react-router-dom";
import { z } from "zod";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import Icon from "../components/Icon";
import LangSwitch from "../components/LangSwitch";
import GpsHero from "../components/GpsHero";

const schema = z.object({
  email: z.string().min(1, t("login.required")).email(t("login.invalid_email")),
  password: z.string().min(1, t("login.required")),
  code: z.string().optional(),
});
type Form = z.infer<typeof schema>;

export default function LoginPage() {
  const { user, login } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [needCode, setNeedCode] = useState(false);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Form>({ resolver: zodResolver(schema) });

  if (user) return <Navigate to="/" replace />;

  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      await login(v.email, v.password, v.code);
    } catch (e) {
      if (e instanceof ApiError && e.message === "mfa_required") { setNeedCode(true); setError(t("login.mfa_needed")); }
      else if (e instanceof ApiError && e.status === 423) setError(t("login.locked"));
      else if (e instanceof ApiError) setError(e.message);
      else setError(t("login.network"));
    }
  });

  const input = "mt-1 w-full rounded-lg border border-slate-300 py-2.5 pl-10 pr-3 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100";
  return (
    <div className="flex min-h-screen bg-[#06122f]">
      <div className="relative hidden flex-1 overflow-hidden bg-[#06122f] lg:block"
        style={{ backgroundImage: "linear-gradient(rgba(255,255,255,.045) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.045) 1px, transparent 1px), radial-gradient(ellipse at 55% 38%, rgba(56,189,248,.20), transparent 60%)", backgroundSize: "48px 48px, 48px 48px, 100% 100%" }}>
        <div className="absolute inset-x-0 top-20 h-[64%] opacity-100"><GpsHero /></div>
        <div className="absolute inset-0 bg-gradient-to-t from-[#06122f] via-transparent to-[#06122f]/70" />
        <div className="relative z-10 flex h-full flex-col justify-between p-12 text-white">
          <div className="flex items-center gap-3 text-xl font-semibold"><span className="grid h-10 w-10 place-items-center rounded-xl bg-sky-400/20 ring-1 ring-sky-300/40"><Icon name="satellite" size={22} /></span>{t("app.name")}</div>
          <div className="mt-auto max-w-md space-y-5 pb-10">
            <h2 className="text-4xl font-bold leading-tight">{t("app.tagline")}</h2>
            <ul className="grid grid-cols-2 gap-3 text-sm text-white/85">
              {([["live", "nav.live"], ["fuel", "nav.fuel"], ["geofences", "nav.geofences"], ["reports", "nav.reports"]] as const).map(([i, k]) => (
                <li key={k} className="flex items-center gap-3 rounded-xl bg-white/5 px-3 py-2 ring-1 ring-white/10 backdrop-blur"><Icon name={i} size={16} className="text-sky-300" />{t(k)}</li>))}
            </ul>
          </div>
          <div className="text-sm text-white/50">© NAVOI GPS EXPORT</div>
        </div>
      </div>
      <div className="relative flex w-full items-center justify-center p-4 lg:w-[480px] lg:bg-white lg:p-12">
        <div className="absolute inset-0 opacity-40 lg:hidden"><GpsHero /></div>
        <form onSubmit={onSubmit} noValidate className="relative w-full max-w-sm space-y-5 rounded-2xl bg-white p-8 shadow-xl lg:p-0 lg:shadow-none">
          <div className="flex items-center justify-between">
            <h1 className="text-2xl font-bold text-brand-900">{t("login.title")}</h1>
            <LangSwitch />
          </div>
          <p className="text-sm text-slate-500">{t("app.name")}</p>
          {error && <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
          <label className="block text-sm font-medium">{t("login.email")}
            <span className="relative block"><Icon name="user" size={16} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
              <input type="email" autoComplete="username" className={input} {...register("email")} /></span>
            {errors.email && <span className="text-xs text-red-600">{errors.email.message}</span>}
          </label>
          <label className="block text-sm font-medium">{t("login.password")}
            <span className="relative block"><Icon name="key" size={16} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
              <input type="password" autoComplete="current-password" className={input} {...register("password")} /></span>
            {errors.password && <span className="text-xs text-red-600">{errors.password.message}</span>}
          </label>
          {needCode && (
            <label className="block text-sm font-medium">{t("login.code")}
              <span className="relative block"><Icon name="key" size={16} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
                <input inputMode="numeric" maxLength={6} autoComplete="one-time-code" className={input} {...register("code")} /></span>
            </label>
          )}
          <button disabled={isSubmitting} className="w-full rounded-lg bg-brand-600 py-2.5 font-medium text-white shadow-sm transition-colors hover:bg-brand-500 disabled:opacity-60">
            {isSubmitting ? t("login.loading") : t("login.submit")}
          </button>
        </form>
      </div>
    </div>
  );
}

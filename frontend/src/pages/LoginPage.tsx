import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate } from "react-router-dom";
import { z } from "zod";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";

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

  const input = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100";
  return (
    <div className="flex min-h-screen items-center justify-center bg-brand-900 p-4">
      <form onSubmit={onSubmit} noValidate className="w-full max-w-sm space-y-4 rounded-2xl bg-white p-8 shadow-xl">
        <h1 className="text-xl font-semibold text-brand-900">{t("app.name")}</h1>
        <p className="text-sm text-slate-500">{t("login.title")}</p>
        {error && <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
        <label className="block text-sm font-medium">{t("login.email")}
          <input type="email" autoComplete="username" className={input} {...register("email")} />
          {errors.email && <span className="text-xs text-red-600">{errors.email.message}</span>}
        </label>
        <label className="block text-sm font-medium">{t("login.password")}
          <input type="password" autoComplete="current-password" className={input} {...register("password")} />
          {errors.password && <span className="text-xs text-red-600">{errors.password.message}</span>}
        </label>
        {needCode && (
          <label className="block text-sm font-medium">{t("login.code")}
            <input inputMode="numeric" maxLength={6} autoComplete="one-time-code" className={input} {...register("code")} />
          </label>
        )}
        <button disabled={isSubmitting} className="w-full rounded-lg bg-brand-600 py-2 font-medium text-white hover:bg-brand-500 disabled:opacity-60">
          {isSubmitting ? t("login.loading") : t("login.submit")}
        </button>
      </form>
    </div>
  );
}

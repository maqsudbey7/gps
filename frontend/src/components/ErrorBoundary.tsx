import { Component, type ReactNode } from "react";
import { t } from "../i18n";

/** Bitta sahifadagi kutilmagan xato butun ilovani bo'sh ekranga aylantirmasligi uchun. */
export default class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error) { console.error("Sahifa xatosi:", error); }
  componentDidUpdate(prev: { resetKey?: string }) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });   // boshqa sahifaga o'tilsa tiklanadi
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-6">
        <p className="font-medium text-red-700">{t("error.page")}</p>
        <button className="mt-3 rounded-lg bg-red-600 px-3 py-1 text-white" onClick={() => location.reload()}>{t("error.reload")}</button>
      </div>
    );
  }
}

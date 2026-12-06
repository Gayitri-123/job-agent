"use client";
import { Loader2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AGENT_STATUS, APP_STATUS, BULK_STATUS, Tone } from "@/lib/format";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

/** Load data with loading/error state; call reload() after mutations. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const reload = useCallback(() => {
    setLoading(true);
    return fn().then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message)).finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { reload(); }, [reload]);
  return { data, error, loading, reload, setData };
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-navy-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-navy-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, actions, children, className, pad = true }: {
  title?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={cx("rounded-xl border border-navy-100 bg-white shadow-card", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-navy-100 px-5 py-3">
          <h2 className="text-sm font-semibold text-navy-900">{title}</h2>
          {actions}
        </header>
      )}
      <div className={pad ? "p-5" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint, icon, accent }: { label: string; value: React.ReactNode; hint?: React.ReactNode; icon?: React.ReactNode; accent?: boolean }) {
  return (
    <div className={cx("rounded-xl border bg-white p-4 shadow-card", accent ? "border-teal-200" : "border-navy-100")}>
      <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-navy-500">
        {label}
        {icon && <span className={accent ? "text-teal-500" : "text-navy-300"}>{icon}</span>}
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums text-navy-900">{value}</div>
      {hint && <div className="mt-1 text-xs text-navy-500">{hint}</div>}
    </div>
  );
}

const TONES: Record<Tone, string> = {
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  blue: "bg-blue-50 text-blue-700 ring-blue-200",
  teal: "bg-teal-50 text-teal-700 ring-teal-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  green: "bg-green-50 text-green-700 ring-green-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  violet: "bg-violet-50 text-violet-700 ring-violet-200",
  navy: "bg-navy-50 text-navy-700 ring-navy-200",
};
const DOT: Record<Tone, string> = {
  slate: "bg-slate-400", blue: "bg-blue-500", teal: "bg-teal-500", amber: "bg-amber-500", green: "bg-green-600",
  red: "bg-red-500", violet: "bg-violet-500", navy: "bg-navy-500",
};

export function Badge({ tone = "slate", children, dot }: { tone?: Tone; children: React.ReactNode; dot?: boolean }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", TONES[tone])}>
      {dot && <span className={cx("h-1.5 w-1.5 rounded-full", DOT[tone])} />}
      {children}
    </span>
  );
}

export function StatusBadge({ status, kind = "app" }: { status: string; kind?: "app" | "bulk" | "agent" }) {
  const s = ({ app: APP_STATUS, bulk: BULK_STATUS, agent: AGENT_STATUS })[kind][status] || { label: status, tone: "slate" as Tone };
  return <Badge tone={s.tone} dot>{s.label}</Badge>;
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger" | "teal"; size?: "sm" | "md"; loading?: boolean };
export function Button({ variant = "primary", size = "md", loading, className, children, disabled, ...rest }: BtnProps) {
  const v = {
    primary: "bg-navy-800 text-white hover:bg-navy-700 disabled:bg-navy-300",
    teal: "bg-teal-500 text-white hover:bg-teal-600 disabled:bg-teal-200",
    secondary: "border border-navy-200 bg-white text-navy-800 hover:bg-navy-50 disabled:text-navy-300",
    ghost: "text-navy-700 hover:bg-navy-50 disabled:text-navy-300",
    danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300",
  }[variant];
  const s = size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm";
  return (
    <button className={cx("inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed", v, s, className)}
      disabled={disabled || loading} {...rest}>
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
}

const field = "w-full rounded-lg border border-navy-200 bg-white px-3 py-2 text-sm text-navy-900 placeholder:text-navy-300 focus:border-teal-400 focus:outline-none focus:ring-2 focus:ring-teal-100";
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(field, p.className)} />;
export const Textarea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cx(field, p.className)} />;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(field, "pr-8", p.className)} />;

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-navy-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-navy-400">{hint}</span>}
    </label>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return <div className="flex items-center gap-2 py-10 text-sm text-navy-400 justify-center"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>;
}

export function ErrorBox({ error, missing }: { error: string | null | undefined; missing?: string[] }) {
  if (!error) return null;
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      {error}
      {missing && missing.length > 0 && <ul className="mt-1 list-disc pl-5">{missing.map((m) => <li key={m}>{m}</li>)}</ul>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="py-10 text-center">
      <div className="text-sm font-medium text-navy-700">{title}</div>
      {children && <div className="mt-1 text-sm text-navy-400">{children}</div>}
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-navy-950/40 p-4 pt-16" onClick={onClose}>
      <div className={cx("w-full rounded-xl bg-white shadow-xl", wide ? "max-w-4xl" : "max-w-lg")} onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-navy-100 px-5 py-3">
          <h3 className="font-semibold text-navy-900">{title}</h3>
          <button onClick={onClose} className="rounded p-1 text-navy-400 hover:bg-navy-50" aria-label="Close"><X className="h-4 w-4" /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Th({ children, className }: { children?: React.ReactNode; className?: string }) {
  return <th className={cx("whitespace-nowrap px-4 py-2.5 text-left text-xs font-semibold uppercase tracking-wide text-navy-500", className)}>{children}</th>;
}
export function Td({ children, className, colSpan }: { children?: React.ReactNode; className?: string; colSpan?: number }) {
  return <td colSpan={colSpan} className={cx("px-4 py-2.5 text-sm text-navy-800", className)}>{children}</td>;
}
export function Table({ head, children }: { head: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-navy-100">
        <thead className="bg-navy-50/60"><tr>{head}</tr></thead>
        <tbody className="divide-y divide-navy-50">{children}</tbody>
      </table>
    </div>
  );
}

let toastSetter: ((t: { msg: string; tone: "ok" | "err" } | null) => void) | null = null;
export function toast(msg: string, tone: "ok" | "err" = "ok") { toastSetter?.({ msg, tone }); }
export function Toaster() {
  const [t, setT] = useState<{ msg: string; tone: "ok" | "err" } | null>(null);
  useEffect(() => { toastSetter = setT; return () => { toastSetter = null; }; }, []);
  useEffect(() => { if (t) { const h = setTimeout(() => setT(null), 3500); return () => clearTimeout(h); } }, [t]);
  if (!t) return null;
  return (
    <div role="status" className={cx("fixed bottom-5 right-5 z-[60] max-w-sm rounded-lg px-4 py-3 text-sm shadow-lg",
      t.tone === "ok" ? "bg-navy-900 text-white" : "bg-red-600 text-white")}>{t.msg}</div>
  );
}

export function ScoreBadge({ score }: { score: number | null | undefined }) {
  if (score == null) return <span className="text-navy-300">—</span>;
  const tone: Tone = score >= 75 ? "teal" : score >= 50 ? "amber" : "red";
  return <Badge tone={tone}>{Math.round(score)}% match</Badge>;
}

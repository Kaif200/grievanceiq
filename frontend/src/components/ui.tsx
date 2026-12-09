import { ReactNode } from "react";

export const RISK_COLORS: Record<string, string> = { Low: "#2f9e6b", Medium: "#c98a1b", High: "#d9622b", Critical: "#d13b3b" };
export const PRI_COLORS: Record<string, string> = { P1: "#d13b3b", P2: "#d9622b", P3: "#c98a1b", P4: "#2f9e6b" };
export const CHART = ["#0f766e", "#3b6ea8", "#b7791f", "#b4452e", "#6b7280", "#5b8a3c", "#2f8fa3", "#8a6d5a"];

export const Card = ({ title, children, right, className = "" }: { title?: string; children: ReactNode; right?: ReactNode; className?: string }) => (
  <div className={`card p-4 ${className}`}>
    {title && <div className="flex items-center justify-between mb-3"><h3 className="font-medium text-[15px]">{title}</h3>{right}</div>}
    {children}
  </div>
);

export const Kpi = ({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: string; tone?: string }) => (
  <div className="card p-4">
    <div className="text-[13px] text-neutral-600">{label}</div>
    <div className="text-[28px] leading-none font-medium mt-2 tabular-nums" style={{ color: tone || "#171717" }}>{value}</div>
    {sub && <div className="text-xs text-neutral-600 mt-2">{sub}</div>}
  </div>
);

export const Badge = ({ text, color }: { text: string; color?: string }) => (
  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-800"><span className="inline-block w-1.5 h-1.5 rounded-full" style={{ background: color || "#8a8a8a" }} />{text}</span>
);
export const RiskBadge = ({ v }: { v: string }) => <Badge text={v} color={RISK_COLORS[v]} />;
export const PriBadge = ({ v }: { v: string }) => <Badge text={v} color={PRI_COLORS[v]} />;

export const Loading = ({ what = "" }: { what?: string }) => <div className="p-6 text-neutral-500 text-sm">Loading {what}…</div>;
export const ErrorBox = ({ e }: { e: any }) => e ? <div className="card p-4 text-red-700 bg-red-50 text-sm">{String(e.message || e)}</div> : null;
export const Note = ({ children }: { children: ReactNode }) => <div className="text-xs text-neutral-500 mt-2">{children}</div>;
export const Banner = ({ children, tone = "amber" }: { children: ReactNode; tone?: "amber" | "red" | "teal" }) => {
  const m = { amber: "bg-amber-50 border-amber-200 text-amber-900", red: "bg-red-50 border-red-200 text-red-900", teal: "bg-teal-50 border-teal-200 text-teal-900" }[tone];
  return <div className={`border rounded-lg px-3 py-2 text-sm ${m}`}>{children}</div>;
};
export const pct = (x: any, d = 1) => x == null || isNaN(x) ? "–" : `${(x * 100).toFixed(d)}%`;
export const num = (x: any, d = 0) => x == null || isNaN(x) ? "–" : Number(x).toLocaleString(undefined, { maximumFractionDigits: d });
export const hrs = (x: any) => x == null || isNaN(x) ? "–" : x >= 48 ? `${(x / 24).toFixed(1)} d` : `${Number(x).toFixed(1)} h`;

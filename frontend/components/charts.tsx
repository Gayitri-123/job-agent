"use client";
import { useState } from "react";

// Validated two-series palette (blue / teal, passes CVD + contrast checks on white).
export const SERIES = { prepared: "#2a78d6", submitted: "#0f9f8f" };

type Series = { key: string; label: string; color: string };

/** Grouped vertical bar chart with hover tooltip, legend and a table fallback for screen readers. */
export function BarChart({ data, series, xKey = "label", height = 200, target }: {
  data: Record<string, any>[]; series: Series[]; xKey?: string; height?: number; target?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = height, padL = 32, padB = 22, padT = 10;
  const max = Math.max(1, target ?? 0, ...data.flatMap((d) => series.map((s) => d[s.key] || 0)));
  const nice = Math.ceil(max / 10) * 10 || 10;
  const plotW = W - padL - 4, plotH = H - padB - padT;
  const groupW = plotW / Math.max(1, data.length);
  const barW = Math.max(3, Math.min(18, (groupW * 0.7) / series.length - 2));
  const y = (v: number) => padT + plotH - (v / nice) * plotH;
  const ticks = [0, nice / 2, nice];
  const step = data.length > 14 ? Math.ceil(data.length / 8) : 1;

  return (
    <div className="relative">
      {series.length > 1 && (
        <div className="mb-2 flex gap-4 text-xs text-navy-600">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />{s.label}
            </span>
          ))}
          {target != null && <span className="inline-flex items-center gap-1.5"><span className="h-0 w-4 border-t border-dashed border-navy-400" />Daily target</span>}
        </div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Bar chart" onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W} y1={y(t)} y2={y(t)} stroke="#e3e9f3" strokeWidth={1} />
            <text x={padL - 6} y={y(t) + 3} textAnchor="end" fontSize={10} fill="#5f78a6">{t}</text>
          </g>
        ))}
        {target != null && <line x1={padL} x2={W} y1={y(target)} y2={y(target)} stroke="#5f78a6" strokeDasharray="4 4" strokeWidth={1} />}
        {data.map((d, i) => {
          const gx = padL + i * groupW + (groupW - series.length * (barW + 2)) / 2;
          return (
            <g key={i} onMouseEnter={() => setHover(i)}>
              <rect x={padL + i * groupW} y={padT} width={groupW} height={plotH} fill={hover === i ? "#f2f5fa" : "transparent"} />
              {series.map((s, si) => {
                const v = d[s.key] || 0;
                const h = Math.max(0, (v / nice) * plotH);
                const x = gx + si * (barW + 2);
                // rounded top, square baseline
                const r = Math.min(4, barW / 2, h);
                return h > 0 ? (
                  <path key={s.key} fill={s.color}
                    d={`M${x},${y(0)} V${y(v) + r} Q${x},${y(v)} ${x + r},${y(v)} H${x + barW - r} Q${x + barW},${y(v)} ${x + barW},${y(v) + r} V${y(0)} Z`} />
                ) : null;
              })}
              {i % step === 0 && <text x={padL + i * groupW + groupW / 2} y={H - 6} textAnchor="middle" fontSize={10} fill="#5f78a6">{d[xKey]}</text>}
            </g>
          );
        })}
        <line x1={padL} x2={W} y1={y(0)} y2={y(0)} stroke="#c4d0e4" />
      </svg>
      {hover != null && data[hover] && (
        <div className="pointer-events-none absolute top-6 rounded-lg border border-navy-100 bg-white px-3 py-2 text-xs shadow-lg"
          style={{ left: `${Math.min(80, ((hover + 0.5) / data.length) * 100)}%` }}>
          <div className="mb-1 font-semibold text-navy-900">{data[hover][xKey]}</div>
          {series.map((s) => (
            <div key={s.key} className="flex items-center gap-2 text-navy-700">
              <span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}
              <span className="ml-auto pl-3 font-medium tabular-nums">{data[hover][s.key] ?? 0}</span>
            </div>
          ))}
        </div>
      )}
      <table className="sr-only">
        <thead><tr><th>{xKey}</th>{series.map((s) => <th key={s.key}>{s.label}</th>)}</tr></thead>
        <tbody>{data.map((d, i) => <tr key={i}><td>{d[xKey]}</td>{series.map((s) => <td key={s.key}>{d[s.key] ?? 0}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/** Daily target progress: hero number + meter. */
export function TargetProgress({ done, target }: { done: number; target: number }) {
  const pct = target ? Math.min(100, (done / target) * 100) : 0;
  const remaining = Math.max(0, target - done);
  return (
    <div>
      <div className="flex items-end justify-between">
        <div>
          <div className="text-4xl font-semibold tabular-nums text-navy-900">{done}<span className="text-lg text-navy-400"> / {target}</span></div>
          <div className="mt-1 text-sm text-navy-500">confirmed submissions today</div>
        </div>
        <div className="text-right">
          <div className="text-2xl font-semibold tabular-nums text-teal-600">{Math.round(pct)}%</div>
          <div className="text-xs text-navy-500">{remaining} remaining</div>
        </div>
      </div>
      <div className="mt-4 h-3 w-full overflow-hidden rounded-full bg-navy-100" role="meter" aria-valuemin={0} aria-valuemax={target} aria-valuenow={done} aria-label="Daily target progress">
        <div className="h-full rounded-full bg-teal-500 transition-all" style={{ width: `${pct}%` }} />
      </div>
      <div className="mt-2 grid grid-cols-3 text-xs text-navy-500">
        <span>Target <b className="text-navy-800">{target}</b></span>
        <span className="text-center">Completed <b className="text-navy-800">{done}</b></span>
        <span className="text-right">Remaining <b className="text-navy-800">{remaining}</b></span>
      </div>
      <p className="mt-3 text-xs text-navy-400">The daily target is a productivity goal, not a guarantee. Only applications with submission evidence count.</p>
    </div>
  );
}

/** Single-series horizontal bars with value labels (status breakdown, per-executive totals). */
export function HBars({ rows, color = SERIES.submitted }: { rows: { label: string; value: number }[]; color?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="space-y-2">
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-3 text-sm" title={`${r.label}: ${r.value}`}>
          <span className="truncate text-navy-600">{r.label}</span>
          <div className="h-2.5 rounded-full bg-navy-50">
            <div className="h-full rounded-full" style={{ width: `${(r.value / max) * 100}%`, background: color }} />
          </div>
          <span className="text-right tabular-nums text-navy-800">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

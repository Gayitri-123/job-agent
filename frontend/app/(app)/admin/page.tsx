"use client";
import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, Briefcase, CheckCircle2, Cpu, FileText, ShieldAlert, Users, UsersRound } from "lucide-react";
import { api, download } from "@/lib/api";
import { APP_STATUS, fmtDate, nf, timeAgo, usd } from "@/lib/format";
import { BarChart, HBars, SERIES } from "@/components/charts";
import { Badge, Button, Card, cx, ErrorBox, PageHeader, Spinner, Stat, StatusBadge, Table, Td, Th, useLoad } from "@/components/ui";

const PERIODS = [["today", "Today"], ["week", "This week"], ["month", "Last 30 days"]] as const;

export default function Admin() {
  const [period, setPeriod] = useState<string>("month");
  const { data: d, error } = useLoad(() => api.get(`/dashboard/admin?period=${period}`), [period]);
  if (error) return <ErrorBox error={error} />;
  if (!d) return <Spinner />;
  const t = d.totals;
  const statusRows = Object.entries(d.status_breakdown as Record<string, number>).map(([k, v]) => ({ label: APP_STATUS[k]?.label ?? k, value: v })).sort((a, b) => b.value - a.value);
  const budgetPct = d.ai.budget ? Math.min(100, (d.ai.month_cost / d.ai.budget) * 100) : 0;
  const series = d.series.filter((s: any) => s.prepared || s.submitted || d.series.length <= 14);

  return (
    <>
      <PageHeader title="Agency overview" subtitle="Productivity, pipeline and AI usage across all executives."
        actions={<>
          <div className="inline-flex rounded-lg border border-navy-200 bg-white p-0.5 text-sm">
            {PERIODS.map(([k, l]) => <button key={k} onClick={() => setPeriod(k)} className={cx("rounded-md px-3 py-1", period === k ? "bg-navy-800 text-white" : "text-navy-600")}>{l}</button>)}
          </div>
          <Button variant="secondary" onClick={() => download(`/reports/executives.csv?period=${period}`)}>Export performance CSV</Button>
        </>} />

      {t.deletion_requests > 0 && (
        <Link href="/candidates" className="mb-4 flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <ShieldAlert className="h-4 w-4" />{t.deletion_requests} candidate erasure request(s) awaiting action.
        </Link>
      )}

      {d.ai.status?.status === "degraded" && (
        <div role="alert" className="mb-4 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div><span className="font-semibold">AI provider is failing — executives are getting built-in engine output.</span> {d.ai.status.last_error} <span className="text-amber-700">(last failure {timeAgo(d.ai.status.last_error_at)})</span> Details in the <Link href="/admin/audit" className="underline">audit log</Link> under “ai.fallback”.</div>
        </div>
      )}

      {t.retention_due > 0 && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          {t.retention_due} candidate record(s) have not been updated within the retention period. Review whether they should be erased.
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-8">
        <Stat label="Candidates" value={nf(t.candidates)} hint={`${t.unassigned_candidates} unassigned`} icon={<Users className="h-4 w-4" />} />
        <Stat label="Executives" value={t.executives} hint={`${t.active_executives_today} active today`} icon={<UsersRound className="h-4 w-4" />} />
        <Stat label="Jobs processed" value={nf(t.jobs)} icon={<Briefcase className="h-4 w-4" />} />
        <Stat label="Resumes" value={nf(t.resumes)} hint={`${nf(t.cover_letters)} cover letters`} icon={<FileText className="h-4 w-4" />} />
        <Stat label="Confirmed apps" value={nf(t.confirmed_applications)} accent icon={<CheckCircle2 className="h-4 w-4" />} />
        <Stat label="Interviews" value={nf(t.interviews)} hint={`${t.offers} offers`} />
        <Stat label="Pending review" value={nf(t.pending_review)} />
        <Stat label="Failed" value={nf(t.failed)} icon={<AlertTriangle className="h-4 w-4" />} />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card title="Applications per day" className="xl:col-span-2">
          <BarChart data={series} series={[{ key: "prepared", label: "Prepared", color: SERIES.prepared }, { key: "submitted", label: "Submitted (confirmed)", color: SERIES.submitted }]} height={220} />
        </Card>
        <Card title="AI usage & cost">
          <div className="flex items-end justify-between">
            <div><div className="text-3xl font-semibold tabular-nums text-navy-900">{usd(d.ai.month_cost)}</div><div className="text-xs text-navy-500">this month · budget {usd(d.ai.budget)} (OpenAI USD)</div></div>
            <Badge tone={d.ai.status?.status === "degraded" ? "amber" : "navy"}><Cpu className="h-3 w-3" />{d.ai.engine}{d.ai.status?.status === "degraded" && " · failing"}</Badge>
          </div>
          <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-navy-100"><div className="h-full rounded-full bg-teal-500" style={{ width: `${budgetPct}%` }} /></div>
          <table className="mt-4 w-full text-sm">
            <thead><tr className="text-left text-xs text-navy-500"><th className="pb-1 font-medium">Operation</th><th className="pb-1 text-right font-medium">Calls</th><th className="pb-1 text-right font-medium">Tokens</th><th className="pb-1 text-right font-medium">Cost</th></tr></thead>
            <tbody>{d.ai.by_operation.map((o: any) => (
              <tr key={o.operation} className="border-t border-navy-50"><td className="py-1.5 text-navy-700">{o.operation.replace(/_/g, " ")}</td><td className="text-right tabular-nums">{nf(o.calls)}</td><td className="text-right tabular-nums">{nf(o.tokens)}</td><td className="text-right tabular-nums">{usd(o.cost)}</td></tr>
            ))}</tbody>
          </table>
          {d.ai.engine.startsWith("local") && <p className="mt-3 text-xs text-navy-400">Running the deterministic local engine (no AI key) — zero AI cost. Set OPENAI_API_KEY (and OPENAI_BASE_URL for OpenRouter or Ollama) to switch.</p>}
        </Card>
      </div>

      <Card title="Executive performance" className="mt-4" pad={false}>
        <Table head={<><Th>Executive</Th><Th>Candidates</Th><Th>Prepared</Th><Th>Resumes</Th><Th>Cover letters</Th><Th>Submitted</Th><Th>Interviews</Th><Th>Failed</Th><Th>Today vs target</Th><Th>Last login</Th><Th /></>}>
          {d.executives.map((e: any) => {
            const pct = e.target ? Math.min(100, (e.today_submitted / e.target) * 100) : 0;
            return (
              <tr key={e.executive_id}>
                <Td className="font-medium">{e.name}{!e.active && <Badge tone="slate">inactive</Badge>}</Td>
                <Td className="tabular-nums">{e.candidates}</Td>
                <Td className="tabular-nums">{nf(e.prepared)}</Td>
                <Td className="tabular-nums">{nf(e.resumes)}</Td>
                <Td className="tabular-nums">{nf(e.cover_letters)}</Td>
                <Td className="font-medium tabular-nums">{nf(e.submitted)}</Td>
                <Td className="tabular-nums">{e.interviews}</Td>
                <Td className="tabular-nums">{e.failed}</Td>
                <Td>
                  <div className="flex items-center gap-2"><div className="h-1.5 w-20 rounded-full bg-navy-100"><div className="h-full rounded-full bg-teal-500" style={{ width: `${pct}%` }} /></div><span className="text-xs tabular-nums text-navy-600">{e.today_submitted}/{e.target}</span></div>
                </Td>
                <Td className="text-xs text-navy-500">{timeAgo(e.last_login_at)}</Td>
                <Td><Link href={`/dashboard?executive_id=${e.executive_id}`} className="text-sm font-medium text-teal-600">Dashboard</Link></Td>
              </tr>
            );
          })}
        </Table>
      </Card>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card title="Pipeline by status"><HBars rows={statusRows} /></Card>
        <Card title="Candidate assignment">
          <HBars rows={d.assignment.map((a: any) => ({ label: a.name, value: a.candidates }))} color={SERIES.prepared} />
          <Link href="/admin/team" className="mt-4 inline-block text-sm font-medium text-teal-600">Manage assignment →</Link>
        </Card>
        <Card title="Failed applications" pad={false}>
          <ul className="max-h-80 divide-y divide-navy-50 overflow-y-auto">
            {d.failed_applications.map((a: any) => (
              <li key={a.id} className="px-5 py-2.5">
                <Link href={`/applications/${a.id}`} className="text-sm font-medium text-navy-900 hover:text-teal-600">{a.candidate_name} → {a.job_title}</Link>
                <div className="text-xs text-navy-500">{a.company} · {a.executive_name} · {fmtDate(a.date_prepared)}</div>
              </li>
            ))}
            {d.failed_bulk_items.map((i: any) => (
              <li key={`b${i.id}`} className="px-5 py-2.5"><div className="flex items-center gap-2 text-sm"><StatusBadge status="failed" kind="bulk" />{i.job_title}</div><div className="text-xs text-red-700">{i.error}</div></li>
            ))}
            {!d.failed_applications.length && !d.failed_bulk_items.length && <li className="px-5 py-6 text-center text-sm text-navy-400">No failures</li>}
          </ul>
        </Card>
      </div>
    </>
  );
}

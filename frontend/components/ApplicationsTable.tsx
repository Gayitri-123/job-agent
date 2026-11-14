"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Download, ExternalLink } from "lucide-react";
import { api, download } from "@/lib/api";
import { APP_STATUS, fmtDate } from "@/lib/format";
import { Badge, Button, Card, Empty, Input, Select, Spinner, StatusBadge, Table, Td, Th, useLoad } from "./ui";

type Filters = { q: string; status: string; candidate_id: string; company: string; title: string; date_from: string; date_to: string; executive_id: string };
const EMPTY: Filters = { q: "", status: "", candidate_id: "", company: "", title: "", date_from: "", date_to: "", executive_id: "" };

export function ApplicationsTable({ title = "Applications", pageSize = 25, showExecutive = false, initial = {} }: {
  title?: string; pageSize?: number; showExecutive?: boolean; initial?: Partial<Filters>;
}) {
  const [f, setF] = useState<Filters>({ ...EMPTY, ...initial });
  const [applied, setApplied] = useState<Filters>({ ...EMPTY, ...initial });
  const [page, setPage] = useState(0);
  const { data: cands } = useLoad(() => api.get("/candidates?limit=500"), []);
  const { data: execs } = useLoad(() => (showExecutive ? api.get("/users/executives") : Promise.resolve([])), [showExecutive]);

  const qs = useMemo(() => {
    const p = new URLSearchParams();
    Object.entries(applied).forEach(([k, v]) => v && p.set(k, v));
    return p.toString();
  }, [applied]);

  const { data, loading } = useLoad(() => api.get(`/applications?${qs}&limit=${pageSize}&offset=${page * pageSize}`), [qs, page]);
  useEffect(() => setPage(0), [qs]);

  const set = (k: keyof Filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const apply = (e?: React.FormEvent) => { e?.preventDefault(); setApplied(f); };
  const pages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;

  return (
    <Card title={title} pad={false}
      actions={<Button size="sm" variant="secondary" onClick={() => download(`/applications/export.csv?${qs}`, "applications.csv")}><Download className="h-3.5 w-3.5" />Export CSV</Button>}>
      <form onSubmit={apply} className="grid gap-2 border-b border-navy-100 p-4 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-8">
        <Input placeholder="Search…" value={f.q} onChange={set("q")} className="xl:col-span-2" />
        <Select value={f.candidate_id} onChange={(e) => { const n = { ...f, candidate_id: e.target.value }; setF(n); setApplied(n); }}>
          <option value="">All candidates</option>
          {cands?.items.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
        </Select>
        <Input placeholder="Company" value={f.company} onChange={set("company")} />
        <Input placeholder="Job title" value={f.title} onChange={set("title")} />
        <Select value={f.status} onChange={(e) => { const n = { ...f, status: e.target.value }; setF(n); setApplied(n); }}>
          <option value="">All statuses</option>
          {Object.entries(APP_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
        <Input type="date" value={f.date_from} onChange={set("date_from")} title="Prepared from" />
        <Input type="date" value={f.date_to} onChange={set("date_to")} title="Prepared to" />
        {showExecutive && (
          <Select value={f.executive_id} onChange={(e) => { const n = { ...f, executive_id: e.target.value }; setF(n); setApplied(n); }}>
            <option value="">All executives</option>
            {(execs as any[] | null)?.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
          </Select>
        )}
        <div className="flex gap-2 xl:col-span-1">
          <Button type="submit" size="sm">Apply</Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => { setF({ ...EMPTY, ...initial }); setApplied({ ...EMPTY, ...initial }); }}>Reset</Button>
        </div>
      </form>
      {data && Object.keys(data.by_status).length > 0 && (
        <div className="flex flex-wrap gap-1.5 border-b border-navy-100 px-4 py-2.5">
          {Object.entries(data.by_status as Record<string, number>).map(([s, n]) => (
            <button key={s} onClick={() => { const nf = { ...f, status: s }; setF(nf); setApplied(nf); }}>
              <Badge tone={APP_STATUS[s]?.tone}>{APP_STATUS[s]?.label ?? s} · {n}</Badge>
            </button>
          ))}
        </div>
      )}
      {loading && !data ? <Spinner /> : !data?.items.length ? <Empty title="No applications match these filters" /> : (
        <Table head={<><Th>Candidate</Th><Th>Role</Th>{showExecutive && <Th>Executive</Th>}<Th>Status</Th><Th>Prepared</Th><Th>Submitted</Th><Th>Evidence</Th><Th /></>}>
          {data.items.map((a: any) => (
            <tr key={a.id} className="hover:bg-navy-50/50">
              <Td><Link href={`/candidates/${a.candidate_id}`} className="font-medium hover:text-teal-600">{a.candidate_name}</Link></Td>
              <Td>
                <div className="font-medium">{a.job_title}</div>
                <div className="text-xs text-navy-500">{a.company}{a.job_reference ? ` · ${a.job_reference}` : ""}</div>
              </Td>
              {showExecutive && <Td className="text-navy-600">{a.executive_name}</Td>}
              <Td><StatusBadge status={a.status} />{a.duplicate_of_id && <div className="mt-1"><Badge tone="amber">Duplicate of #{a.duplicate_of_id}</Badge></div>}</Td>
              <Td className="whitespace-nowrap text-navy-600">{fmtDate(a.date_prepared, true)}</Td>
              <Td className="whitespace-nowrap text-navy-600">{fmtDate(a.date_submitted, true)}</Td>
              <Td>{a.has_evidence ? <Badge tone="teal">Confirmed</Badge> : <span className="text-xs text-navy-400">None</span>}</Td>
              <Td className="whitespace-nowrap text-right">
                {a.application_url && <a href={a.application_url} target="_blank" rel="noreferrer" className="mr-3 inline-flex text-navy-400 hover:text-teal-600" title="Employer application page"><ExternalLink className="h-4 w-4" /></a>}
                <Link href={`/applications/${a.id}`} className="text-sm font-medium text-teal-600 hover:text-teal-700">Open</Link>
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {data && data.total > pageSize && (
        <div className="flex items-center justify-between border-t border-navy-100 px-4 py-3 text-sm text-navy-500">
          <span>{data.total} applications · page {page + 1} of {pages}</span>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" variant="secondary" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

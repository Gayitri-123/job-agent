"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckCheck, Play, RefreshCw } from "lucide-react";
import { api, download } from "@/lib/api";
import { BULK_STATUS } from "@/lib/format";
import { Badge, Button, Card, ErrorBox, PageHeader, ScoreBadge, Select, Spinner, StatusBadge, Table, Td, Th, toast, useLoad } from "@/components/ui";

const ACTIVE = ["analysing", "resume_generated", "cover_letter_generated"];

export default function BatchPage() {
  const { id } = useParams<{ id: string }>();
  const { data: b, error, reload } = useLoad(() => api.get(`/bulk/batches/${id}`), [id]);
  const { data: cands } = useLoad(() => api.get("/candidates?status=active"), []);
  const [sel, setSel] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);

  const working = b?.items.some((i: any) => i.queued || ACTIVE.includes(i.status));
  useEffect(() => {
    if (!working) return;
    const h = setInterval(reload, 2000);
    return () => clearInterval(h);
  }, [working, reload]);

  if (error) return <ErrorBox error={error} />;
  if (!b) return <Spinner />;

  const total = b.items.length;
  const done = b.items.filter((i: any) => ["awaiting_review", "ready_to_apply", "submitted"].includes(i.status)).length;

  async function process(ids?: number[]) {
    setBusy(true);
    try {
      const r = await api.post(`/bulk/batches/${id}/process`, { item_ids: ids?.length ? ids : null });
      toast(`${r.queued} queued${r.skipped_no_candidate ? ` · ${r.skipped_no_candidate} skipped (no candidate)` : ""}`);
      setSel([]);
      reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  }
  async function approveSelected() {
    const ids = b.items.filter((i: any) => sel.includes(i.id) && i.status === "awaiting_review").map((i: any) => i.id);
    for (const iid of ids) await api.post(`/bulk/items/${iid}/approve`);
    toast(`${ids.length} item(s) marked reviewed`);
    setSel([]);
    reload();
  }

  return (
    <>
      <PageHeader title={b.name} subtitle={`${total} jobs · template ${b.template}${b.generate_cover_letters ? " · with cover letters" : ""}`}
        actions={<>
          <Button variant="secondary" onClick={reload}><RefreshCw className="h-4 w-4" />Refresh</Button>
          <Button variant="teal" onClick={() => process(sel)} loading={busy}><Play className="h-4 w-4" />{sel.length ? `Process ${sel.length} selected` : "Process all pending"}</Button>
        </>} />

      <Card className="mb-4">
        <div className="flex flex-wrap items-center gap-4">
          <div className="min-w-[200px] flex-1">
            <div className="mb-1 flex justify-between text-xs text-navy-500"><span>Generated & in review</span><span className="tabular-nums">{done}/{total}</span></div>
            <div className="h-2.5 overflow-hidden rounded-full bg-navy-100"><div className="h-full rounded-full bg-teal-500 transition-all" style={{ width: `${total ? (done / total) * 100 : 0}%` }} /></div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(b.counts as Record<string, number>).map(([s, n]) => <Badge key={s} tone={BULK_STATUS[s]?.tone} dot>{BULK_STATUS[s]?.label ?? s} · {n}</Badge>)}
          </div>
          {working && <span className="flex items-center gap-1.5 text-xs text-teal-700"><RefreshCw className="h-3 w-3 animate-spin" />Worker processing…</span>}
        </div>
      </Card>

      {sel.length > 0 && (
        <div className="mb-3 flex items-center gap-2 rounded-lg bg-teal-50 px-4 py-2 text-sm">
          <span className="font-medium">{sel.length} selected</span>
          <Button size="sm" variant="secondary" onClick={approveSelected}><CheckCheck className="h-3.5 w-3.5" />Mark documents reviewed</Button>
        </div>
      )}

      <Card pad={false}>
        <Table head={<>
          <Th><input type="checkbox" aria-label="Select all" checked={sel.length === total && total > 0} onChange={(e) => setSel(e.target.checked ? b.items.map((i: any) => i.id) : [])} /></Th>
          <Th>Job</Th><Th>Candidate</Th><Th>Status</Th><Th>Match</Th><Th>Documents</Th><Th />
        </>}>
          {b.items.map((i: any) => (
            <tr key={i.id} className="align-top">
              <Td><input type="checkbox" aria-label={`Select ${i.job_title}`} checked={sel.includes(i.id)} onChange={(e) => setSel(e.target.checked ? [...sel, i.id] : sel.filter((x) => x !== i.id))} /></Td>
              <Td><div className="font-medium">{i.job_title}</div><div className="text-xs text-navy-500">{i.company}</div></Td>
              <Td>
                {["pending", "failed"].includes(i.status) && !i.queued ? (
                  <Select value={i.candidate_id ?? ""} className="min-w-[11rem]" onChange={async (e) => {
                    await api.patch(`/bulk/items/${i.id}`, { candidate_id: e.target.value ? Number(e.target.value) : null });
                    reload();
                  }}>
                    <option value="">— Select —</option>
                    {cands?.items.filter((c: any) => c.consent_processing).map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
                  </Select>
                ) : <span>{i.candidate_name}</span>}
              </Td>
              <Td>
                <StatusBadge status={i.status} kind="bulk" />
                {i.queued && i.status === "pending" && <div className="mt-1 text-xs text-navy-400">Queued</div>}
                {i.error && <div className="mt-1 max-w-xs text-xs text-red-700">{i.error}</div>}
              </Td>
              <Td><ScoreBadge score={i.match_score} /></Td>
              <Td className="whitespace-nowrap">
                {i.resume_version_id && <Button size="sm" variant="ghost" onClick={() => download(`/resumes/${i.resume_version_id}/download?format=pdf`)}>CV</Button>}
                {i.cover_letter_id && <Button size="sm" variant="ghost" onClick={() => download(`/cover-letters/${i.cover_letter_id}/download?format=pdf`)}>Letter</Button>}
              </Td>
              <Td className="whitespace-nowrap text-right">
                {i.resume_version_id && <Link className="mr-3 text-sm font-medium text-navy-600 hover:text-teal-600" href={`/builder?candidate=${i.candidate_id}&job=${i.job_id}&resume=${i.resume_version_id}`}>Review CV</Link>}
                {i.application_id && <Link className="text-sm font-medium text-teal-600" href={`/applications/${i.application_id}`}>Application</Link>}
              </Td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}

"use client";
import Link from "next/link";
import { useState } from "react";
import { ExternalLink, Sparkles, Users } from "lucide-react";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, Empty, Input, Modal, PageHeader, ScoreBadge, Spinner, Table, Td, Th, useLoad } from "@/components/ui";

export default function Jobs() {
  const [q, setQ] = useState("");
  const { data, loading } = useLoad(() => api.get(`/jobs?limit=200${q ? `&q=${encodeURIComponent(q)}` : ""}`), [q]);
  const [matchFor, setMatchFor] = useState<any>(null);
  const { data: matches } = useLoad(() => (matchFor ? api.get(`/jobs/${matchFor.id}/suggest-candidates?limit=8`) : Promise.resolve(null)), [matchFor?.id]);

  return (
    <>
      <PageHeader title="Jobs" subtitle="Job descriptions added manually, uploaded, imported via CSV or authorised feeds."
        actions={<Link href="/builder" className="inline-flex items-center gap-1.5 rounded-lg bg-teal-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-teal-700"><Sparkles className="h-4 w-4" />Add JD & tailor CV</Link>} />
      <Card pad={false}>
        <div className="border-b border-navy-100 p-4"><Input placeholder="Search title or company…" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-md" /></div>
        {loading && !data ? <Spinner /> : !(data as any[])?.length ? <Empty title="No jobs found" /> : (
          <Table head={<><Th>Job</Th><Th>Location</Th><Th>Reference</Th><Th>Source</Th><Th>Analysed</Th><Th>Added</Th><Th /></>}>
            {(data as any[]).map((j) => (
              <tr key={j.id}>
                <Td><div className="font-medium">{j.title}</div><div className="text-xs text-navy-500">{j.company}</div></Td>
                <Td className="text-navy-600">{j.location || "—"}</Td>
                <Td className="text-xs text-navy-500">{j.job_reference || "—"}</Td>
                <Td><Badge tone="navy">{j.source.replace(/_/g, " ")}</Badge></Td>
                <Td>{j.analysed ? <Badge tone="teal">Yes</Badge> : <Badge>No</Badge>}</Td>
                <Td className="whitespace-nowrap text-xs text-navy-500">{fmtDate(j.created_at)}</Td>
                <Td className="whitespace-nowrap text-right">
                  {j.url && <a href={j.url} target="_blank" rel="noreferrer" className="mr-3 inline-flex text-navy-400 hover:text-teal-600" title="Open posting"><ExternalLink className="h-4 w-4" /></a>}
                  <Button size="sm" variant="ghost" onClick={() => setMatchFor(j)}><Users className="h-3.5 w-3.5" />Match</Button>
                  <Link href={`/builder?job=${j.id}`} className="ml-2 text-sm font-medium text-teal-600">Tailor CV</Link>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Modal open={!!matchFor} onClose={() => setMatchFor(null)} title={matchFor ? `Candidates for ${matchFor.title}` : ""}>
        {!matches ? <Spinner /> : !(matches as any[]).length ? <Empty title="No active candidates" /> : (
          <ul className="divide-y divide-navy-50">
            {(matches as any[]).map((m) => (
              <li key={m.candidate_id} className="flex items-center justify-between py-2.5">
                <div>
                  <div className="text-sm font-medium text-navy-900">{m.full_name}</div>
                  <div className="text-xs text-navy-500">{m.matched_skills.join(", ") || "No matched skills"}{m.gaps ? ` · ${m.gaps} gap(s)` : ""}</div>
                </div>
                <div className="flex items-center gap-3">
                  <ScoreBadge score={m.score} />
                  <Link href={`/builder?candidate=${m.candidate_id}&job=${matchFor.id}`} className="text-sm font-medium text-teal-600">Tailor</Link>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Modal>
    </>
  );
}

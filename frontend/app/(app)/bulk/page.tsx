"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ClipboardPaste, FileSpreadsheet, Rss, Trash2, Wand2 } from "lucide-react";
import { api } from "@/lib/api";
import { BULK_STATUS, fmtDate } from "@/lib/format";
import { Check } from "@/components/CandidateForm";
import { Badge, Button, Card, cx, Empty, ErrorBox, Field, Input, PageHeader, Select, Spinner, Table, Td, Textarea, Th, toast, useLoad } from "@/components/ui";

type Row = { title: string; company: string; description: string; url?: string | null; job_reference?: string | null; location?: string | null; salary?: string | null; candidate_id?: number | null; source?: string; _scores?: any[] };

const SAMPLE = `Title: Reporting Analyst
Company: Kestrel Analytics
Location: Leeds
URL: https://careers.example.org/kestrel/ra-221
Ref: KA-221
We need a Reporting Analyst.
Essential:
- SQL
- Excel
- Power BI
Desirable:
- Python
---
Title: Payroll Assistant
Company: Pennine Accountancy
Location: Manchester
Ref: PA-77
Requirements:
- Payroll
- Sage
- Advanced Excel
- AAT`;

export default function Bulk() {
  const router = useRouter();
  const { data: batches, loading } = useLoad(() => api.get("/bulk/batches"), []);
  const { data: cands } = useLoad(() => api.get("/candidates?status=active"), []);
  const { data: templates } = useLoad(() => api.get("/templates"), []);
  const { data: feeds } = useLoad(() => api.get("/jobs/feeds"), []);
  const [mode, setMode] = useState<"paste" | "csv" | "feed">("paste");
  const [text, setText] = useState("");
  const [feed, setFeed] = useState({ source: "company_boards", keywords: "", location: "", part_time: false });
  useEffect(() => {
    const list = feeds as any[] | null;
    if (!list?.length) return;
    if (!list.some((f) => f.id === feed.source && f.configured)) {
      const first = list.find((f) => f.configured);
      if (first) setFeed((prev) => ({ ...prev, source: first.id }));
    }
  }, [feeds, feed.source]);
  const [rows, setRows] = useState<Row[]>([]);
  const [name, setName] = useState(`Batch ${new Date().toLocaleDateString("en-GB")}`);
  const [template, setTemplate] = useState("ats");
  const [letters, setLetters] = useState(true);
  const [processNow, setProcessNow] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [warn, setWarn] = useState<string[]>([]);

  const go = async (key: string, fn: () => Promise<void>) => {
    setBusy(key); setErr(null);
    try { await fn(); } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  };
  const addRows = (r: Row[]) => { setRows((prev) => [...prev, ...r]); toast(`${r.length} job(s) added`); };

  const parseText = () => go("parse", async () => addRows(await api.post("/bulk/parse-text", { text })));
  const parseCsv = (f: File) => go("parse", async () => {
    const fd = new FormData(); fd.append("file", f);
    const r = await api.upload("/bulk/parse-csv", fd);
    setWarn(r.errors);
    addRows(r.jobs);
  });
  const searchFeed = () => go("parse", async () => addRows(await api.post("/jobs/feeds/search", feed)));
  const suggest = () => go("suggest", async () => {
    const res: any[][] = await api.post("/bulk/suggest", { jobs: rows.map(({ _scores, ...r }) => r), top: 3 });
    setRows(rows.map((r, i) => ({ ...r, _scores: res[i], candidate_id: r.candidate_id ?? (res[i]?.[0]?.score >= 40 ? res[i][0].candidate_id : null) })));
  });
  const create = () => go("create", async () => {
    const b = await api.post("/bulk/batches", { name, template, generate_cover_letters: letters, process_now: processNow, jobs: rows.map(({ _scores, ...r }) => ({ ...r, source: r.source || "bulk" })) });
    toast(`Batch created with ${b.items.length} jobs`);
    router.push(`/bulk/${b.id}`);
  });

  const assigned = rows.filter((r) => r.candidate_id).length;

  return (
    <>
      <PageHeader title="Bulk processing" subtitle="Load many JDs, match candidates, and generate tailored CVs and cover letters in the background queue. Everything lands in review before it can be submitted." />

      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <div className="space-y-4">
          <Card title="1 · Add jobs">
            <div className="mb-3 inline-flex rounded-lg border border-navy-200 p-0.5 text-sm">
              {([["paste", "Paste JDs", ClipboardPaste], ["csv", "CSV upload", FileSpreadsheet], ["feed", "Authorised feed", Rss]] as const).map(([m, l, Icon]) => (
                <button key={m} onClick={() => setMode(m)} className={cx("flex items-center gap-1.5 rounded-md px-3 py-1", mode === m ? "bg-navy-800 text-white" : "text-navy-600")}><Icon className="h-3.5 w-3.5" />{l}</button>
              ))}
            </div>
            {mode === "paste" && (
              <>
                <Textarea rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Separate jobs with a line containing ---\nOptional header lines: Title:, Company:, Location:, URL:, Ref:, Salary:"} className="font-mono text-xs" />
                <div className="mt-2 flex gap-2">
                  <Button onClick={parseText} loading={busy === "parse"} disabled={!text.trim()}>Split into jobs</Button>
                  <Button variant="ghost" onClick={() => setText(SAMPLE)}>Insert example</Button>
                </div>
              </>
            )}
            {mode === "csv" && (
              <div className="text-sm text-navy-600">
                <p>Header row with: <code className="rounded bg-navy-50 px-1">title, company, description, url, job_reference, location, salary, candidate_email</code>. <code>candidate_email</code> is optional and matched to your candidates.</p>
                <input type="file" accept=".csv" className="mt-3" onChange={(e) => e.target.files?.[0] && parseCsv(e.target.files[0])} />
              </div>
            )}
            {mode === "feed" && (
              <div>
                <div className="grid gap-2 sm:grid-cols-[1fr_1fr_1fr_auto]">
                  <Select value={feed.source} onChange={(e) => setFeed({ ...feed, source: e.target.value })}>
                    {(feeds as any[] | null)?.map((f) => <option key={f.id} value={f.id} disabled={!f.configured}>{f.name}{f.configured ? "" : " (API key not configured)"}</option>)}
                  </Select>
                  <Input placeholder="Keywords" value={feed.keywords} onChange={(e) => setFeed({ ...feed, keywords: e.target.value })} />
                  <Input placeholder="Location" value={feed.location} onChange={(e) => setFeed({ ...feed, location: e.target.value })} />
                  <Button onClick={searchFeed} loading={busy === "parse"}>Import</Button>
                </div>
                <div className="mt-2"><Check label="Part-time roles only" checked={feed.part_time} onChange={(v) => setFeed({ ...feed, part_time: v })} /></div>
              </div>
            )}
            {warn.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs text-amber-800">{warn.map((w) => <li key={w}>{w}</li>)}</ul>}
          </Card>

          <Card title={`2 · Review jobs & candidates (${rows.length})`} pad={false}
            actions={rows.length > 0 && <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={suggest} loading={busy === "suggest"}><Wand2 className="h-3.5 w-3.5" />Auto-match candidates</Button>
              <Button size="sm" variant="ghost" onClick={() => setRows([])}>Clear</Button>
            </div>}>
            {!rows.length ? <Empty title="No jobs loaded">Paste JDs, upload a CSV, or import from an authorised feed.</Empty> : (
              <Table head={<><Th>Job</Th><Th>Candidate</Th><Th>Suggested matches</Th><Th /></>}>
                {rows.map((r, i) => (
                  <tr key={i}>
                    <Td>
                      <div className="font-medium">{r.title}</div>
                      <div className="text-xs text-navy-500">{r.company}{r.location ? ` · ${r.location}` : ""}{r.job_reference ? ` · ${r.job_reference}` : ""}</div>
                    </Td>
                    <Td>
                      <Select value={r.candidate_id ?? ""} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, candidate_id: e.target.value ? Number(e.target.value) : null } : x))} className="min-w-[12rem]">
                        <option value="">— No candidate —</option>
                        {cands?.items.filter((c: any) => c.consent_processing).map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
                      </Select>
                    </Td>
                    <Td>
                      <div className="flex flex-wrap gap-1">
                        {r._scores?.map((s) => (
                          <button key={s.candidate_id} onClick={() => setRows(rows.map((x, j) => j === i ? { ...x, candidate_id: s.candidate_id } : x))} title={`Use ${s.full_name}`}>
                            <Badge tone={s.candidate_id === r.candidate_id ? "teal" : "slate"}>{s.full_name.split(" ")[0]} {s.score}%</Badge>
                          </button>
                        )) ?? <span className="text-xs text-navy-400">Run auto-match</span>}
                      </div>
                    </Td>
                    <Td><button aria-label="Remove" onClick={() => setRows(rows.filter((_, j) => j !== i))} className="text-navy-300 hover:text-red-600"><Trash2 className="h-4 w-4" /></button></Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="3 · Create batch">
            <div className="space-y-3">
              <Field label="Batch name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label="CV template">
                <Select value={template} onChange={(e) => setTemplate(e.target.value)}>
                  {(templates as any[] | null)?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </Select>
              </Field>
              <Check label="Generate cover letters" checked={letters} onChange={setLetters} />
              <Check label="Queue for AI processing immediately" checked={processNow} onChange={setProcessNow} />
              <p className="text-xs text-navy-500">{rows.length} jobs · {assigned} with a candidate. Jobs without a candidate are saved but not processed.</p>
              <ErrorBox error={err} />
              <Button className="w-full" variant="teal" disabled={!rows.length || !name} onClick={create} loading={busy === "create"}>Create batch</Button>
            </div>
          </Card>

          <Card title="Recent batches" pad={false}>
            {loading ? <Spinner /> : !(batches as any[])?.length ? <Empty title="No batches yet" /> : (
              <ul className="divide-y divide-navy-50">
                {(batches as any[]).map((b) => (
                  <li key={b.id}>
                    <Link href={`/bulk/${b.id}`} className="block px-5 py-3 hover:bg-navy-50/50">
                      <div className="flex justify-between text-sm"><span className="font-medium text-navy-900">{b.name}</span><span className="text-navy-500">{b.total} jobs</span></div>
                      <div className="mt-1 flex flex-wrap gap-1">{Object.entries(b.counts as Record<string, number>).map(([s, n]) => <Badge key={s} tone={BULK_STATUS[s]?.tone}>{BULK_STATUS[s]?.label ?? s} {n}</Badge>)}</div>
                      <div className="mt-1 text-xs text-navy-400">{fmtDate(b.created_at, true)}</div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}


"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { FileUp, ScanSearch, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { MatchPanel, Template } from "@/components/Resume";
import { ResumeWorkspace } from "@/components/ResumeWorkspace";
import { Badge, Button, Card, cx, ErrorBox, Field, Input, PageHeader, ScoreBadge, Select, Spinner, Textarea, useLoad } from "@/components/ui";
import { Check } from "@/components/CandidateForm";

const STEPS = ["Candidate", "Job description", "Analysis", "Tailored CV"];

function Builder() {
  const sp = useSearchParams();
  const router = useRouter();
  const resumeId = sp.get("resume");
  const [candidateId, setCandidateId] = useState(sp.get("candidate") || "");
  const [jobId, setJobId] = useState(sp.get("job") || "");
  const [mode, setMode] = useState<"paste" | "upload" | "existing">("paste");
  const [jd, setJd] = useState({ title: "", company: "", location: "", url: "", job_reference: "", salary: "", description: "" });
  const [file, setFile] = useState<File | null>(null);
  const [template, setTemplate] = useState("modern");
  const [withLetter, setWithLetter] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [letterId, setLetterId] = useState<number | null>(null);

  const { data: cands } = useLoad(() => api.get("/candidates?status=active"), []);
  const { data: templates } = useLoad<Template[]>(() => api.get("/templates"), []);
  const { data: jobs } = useLoad(() => api.get("/jobs?limit=100"), []);
  const { data: job, setData: setJob } = useLoad(() => (jobId ? api.get(`/jobs/${jobId}`) : Promise.resolve(null)), [jobId]);
  const { data: match } = useLoad(() => (jobId && candidateId ? api.get(`/jobs/${jobId}/match/${candidateId}`) : Promise.resolve(null)), [jobId, candidateId, job?.analysis?.engine]);
  const { data: suggestions } = useLoad(() => (jobId ? api.get(`/jobs/${jobId}/suggest-candidates?limit=4`) : Promise.resolve(null)), [jobId]);

  const candidate = cands?.items.find((c: any) => String(c.id) === candidateId);
  useEffect(() => {
    const p = new URLSearchParams();
    if (candidateId) p.set("candidate", candidateId);
    if (jobId) p.set("job", jobId);
    if (resumeId) p.set("resume", resumeId);
    router.replace(`/builder?${p}`, { scroll: false });
  }, [candidateId, jobId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function addJob() {
    setBusy("jd");
    setErr(null);
    try {
      let j;
      if (mode === "upload") {
        if (!file) throw new Error("Choose a JD file");
        const fd = new FormData();
        fd.append("file", file);
        Object.entries({ title: jd.title, company: jd.company, url: jd.url, job_reference: jd.job_reference }).forEach(([k, v]) => fd.append(k, v));
        j = await api.upload("/jobs/upload", fd);
        if (!j.analysis) j = await api.post(`/jobs/${j.id}/analyse`);
      } else {
        if (!jd.title || !jd.company || jd.description.length < 30) throw new Error("Add a title, company and the full job description");
        j = await api.post("/jobs", { ...jd, analyse: true });
      }
      setJob(j);
      setJobId(String(j.id));
    } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  }

  async function generate() {
    setBusy("gen");
    setErr(null);
    try {
      const r = await api.post("/resumes/generate", { candidate_id: Number(candidateId), job_id: Number(jobId), template, with_cover_letter: withLetter });
      setLetterId(r.cover_letter?.id ?? null);
      router.push(`/builder?candidate=${candidateId}&job=${jobId}&resume=${r.resume.id}`);
    } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  }

  const step = resumeId ? 3 : jobId && candidateId ? 2 : candidateId ? 1 : 0;

  return (
    <>
      <PageHeader title="AI Resume Builder" subtitle="Tailor an ATS-friendly UK CV to a job description using only verified candidate information." />
      <ol className="mb-5 flex flex-wrap gap-2 text-sm">
        {STEPS.map((s, i) => (
          <li key={s} className={cx("flex items-center gap-2 rounded-full px-3 py-1", i <= step ? "bg-navy-800 text-white" : "bg-white text-navy-400 ring-1 ring-navy-100")}>
            <span className={cx("grid h-5 w-5 place-items-center rounded-full text-xs", i <= step ? "bg-teal-500" : "bg-navy-100 text-navy-500")}>{i + 1}</span>{s}
          </li>
        ))}
      </ol>

      {resumeId && templates ? (
        <>
          <div className="mb-3"><Button variant="ghost" size="sm" onClick={() => router.push(`/builder?candidate=${candidateId}&job=${jobId}`)}>← Back to analysis</Button></div>
          <ResumeWorkspace resumeId={Number(resumeId)} letterId={letterId} templates={templates} />
        </>
      ) : (
        <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
          <div className="space-y-4">
            <Card title="1 · Candidate">
              <Select value={candidateId} onChange={(e) => setCandidateId(e.target.value)}>
                <option value="">Select a candidate…</option>
                {cands?.items.map((c: any) => <option key={c.id} value={c.id} disabled={!c.consent_processing}>{c.full_name} — {c.headline || "—"}{!c.consent_processing ? " (no consent)" : ""}</option>)}
              </Select>
              {candidate && (
                <div className="mt-3 flex flex-wrap gap-1">{candidate.skills.map((s: string) => <Badge key={s} tone="navy">{s}</Badge>)}</div>
              )}
            </Card>

            <Card title="2 · Job description" actions={job && <Button size="sm" variant="ghost" onClick={() => { setJobId(""); setJob(null); }}>Change job</Button>}>
              {job ? (
                <div>
                  <div className="font-semibold text-navy-900">{job.title}</div>
                  <div className="text-sm text-navy-500">{job.company}{job.location ? ` · ${job.location}` : ""}{job.job_reference ? ` · ${job.job_reference}` : ""}</div>
                  <pre className="mt-3 max-h-64 overflow-y-auto whitespace-pre-wrap rounded-lg bg-navy-50 p-3 font-sans text-xs text-navy-700">{job.description}</pre>
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="inline-flex rounded-lg border border-navy-200 p-0.5 text-sm">
                    {(["paste", "upload", "existing"] as const).map((m) => (
                      <button key={m} onClick={() => setMode(m)} className={cx("rounded-md px-3 py-1", mode === m ? "bg-navy-800 text-white" : "text-navy-600")}>
                        {m === "paste" ? "Paste JD" : m === "upload" ? "Upload file" : "Saved job"}
                      </button>
                    ))}
                  </div>
                  {mode === "existing" ? (
                    <Select value={jobId} onChange={(e) => setJobId(e.target.value)}>
                      <option value="">Select a saved job…</option>
                      {(jobs as any[] | null)?.map((j) => <option key={j.id} value={j.id}>{j.title} — {j.company}</option>)}
                    </Select>
                  ) : (
                    <>
                      <div className="grid gap-2 sm:grid-cols-3">
                        <Field label={mode === "upload" ? "Job title (optional)" : "Job title *"}><Input value={jd.title} onChange={(e) => setJd({ ...jd, title: e.target.value })} /></Field>
                        <Field label={mode === "upload" ? "Company (optional)" : "Company *"}><Input value={jd.company} onChange={(e) => setJd({ ...jd, company: e.target.value })} /></Field>
                        <Field label="Job reference"><Input value={jd.job_reference} onChange={(e) => setJd({ ...jd, job_reference: e.target.value })} /></Field>
                        <Field label="Application URL"><Input value={jd.url} onChange={(e) => setJd({ ...jd, url: e.target.value })} placeholder="https://" /></Field>
                        {mode === "paste" && <Field label="Location"><Input value={jd.location} onChange={(e) => setJd({ ...jd, location: e.target.value })} /></Field>}
                        {mode === "paste" && <Field label="Salary"><Input value={jd.salary} onChange={(e) => setJd({ ...jd, salary: e.target.value })} /></Field>}
                      </div>
                      {mode === "paste"
                        ? <Field label="Full job description *"><Textarea rows={10} value={jd.description} onChange={(e) => setJd({ ...jd, description: e.target.value })} placeholder="Paste the complete job description, including requirements and desirable criteria." /></Field>
                        : <input type="file" accept=".pdf,.docx,.txt" onChange={(e) => setFile(e.target.files?.[0] || null)} className="text-sm" />}
                      <Button onClick={addJob} loading={busy === "jd"}>{mode === "upload" ? <FileUp className="h-4 w-4" /> : <ScanSearch className="h-4 w-4" />}Analyse JD</Button>
                    </>
                  )}
                </div>
              )}
            </Card>

            {job && candidateId && (
              <Card title="3 · Generate">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="CV template">
                    <Select value={template} onChange={(e) => setTemplate(e.target.value)}>
                      {templates?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                    </Select>
                  </Field>
                  <div className="pt-6"><Check label="Also generate a cover letter" checked={withLetter} onChange={setWithLetter} /></div>
                </div>
                {template && <p className="mt-1 text-xs text-navy-400">{templates?.find((t) => t.id === template)?.description}</p>}
                <ErrorBox error={err} />
                <Button className="mt-4" variant="teal" onClick={generate} loading={busy === "gen"}><Sparkles className="h-4 w-4" />Generate tailored CV</Button>
              </Card>
            )}
            {!job && <ErrorBox error={err} />}
          </div>

          <div className="space-y-4">
            {match ? <Card title="JD vs candidate"><MatchPanel match={match} analysis={job?.analysis} /></Card>
              : <Card title="JD vs candidate"><p className="text-sm text-navy-400">Select a candidate and a job to see required skills, matches and gaps.</p></Card>}
            {suggestions && (suggestions as any[]).length > 0 && (
              <Card title="Best-matching candidates for this job">
                <ul className="space-y-2">
                  {(suggestions as any[]).map((s) => (
                    <li key={s.candidate_id}>
                      <button className={cx("flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-sm hover:bg-navy-50", String(s.candidate_id) === candidateId && "bg-teal-50")}
                        onClick={() => setCandidateId(String(s.candidate_id))}>
                        <span><span className="font-medium text-navy-900">{s.full_name}</span><span className="block text-xs text-navy-500">{s.headline}</span></span>
                        <ScoreBadge score={s.score} />
                      </button>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>
        </div>
      )}
    </>
  );
}

export default function Page() {
  return <Suspense fallback={<Spinner />}><Builder /></Suspense>;
}

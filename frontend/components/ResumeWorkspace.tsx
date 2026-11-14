"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckCircle2, Columns2, Download, Eye, FileDown, Mail, PencilLine, Save, Send, Sparkles } from "lucide-react";
import { api, ApiError, download, openPdf } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AIFallbackNotice, MatchPanel, ResumeContent, ResumeEditor, ResumeView, Template } from "./Resume";
import { Badge, Button, Card, cx, ErrorBox, Select, Spinner, Textarea, toast, useLoad } from "./ui";

/** Review → edit → export a tailored CV version, its cover letter, and turn it into an application. */
export function ResumeWorkspace({ resumeId, letterId: initialLetter, templates }: { resumeId: number; letterId?: number | null; templates: Template[] }) {
  const router = useRouter();
  const { user } = useAuth();
  const { data: rv, setData: setRv, error } = useLoad(() => api.get(`/resumes/${resumeId}`), [resumeId]);
  const [tab, setTab] = useState<"compare" | "edit" | "preview">("compare");
  const [draft, setDraft] = useState<ResumeContent | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [letterId, setLetterId] = useState<number | null>(initialLetter ?? null);
  const [letter, setLetter] = useState<any>(null);
  const [letterBody, setLetterBody] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [dup, setDup] = useState<number | null>(null);

  useEffect(() => { if (rv) { setDraft(rv.content); setDirty(false); } }, [rv?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setLetterId(initialLetter ?? null); }, [initialLetter]);
  // Re-opening an existing CV: attach the latest cover letter written for the same job.
  useEffect(() => {
    if (!rv || initialLetter || user?.role === "candidate") return;
    api.get(`/candidates/${rv.candidate_id}`).then((c) => {
      const l = (c.cover_letters || []).find((x: any) => x.job_id === rv.job_id);
      if (l) setLetterId(l.id);
    }).catch(() => {});
  }, [rv?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!letterId) { setLetter(null); return; }
    api.get(`/cover-letters/${letterId}`).then((l) => { setLetter(l); setLetterBody(l.body); });
  }, [letterId]);

  if (error) return <ErrorBox error={error} />;
  if (!rv || !draft) return <Spinner label="Loading CV…" />;
  const tpl = templates.find((t) => t.id === rv.template);

  async function save(extra: Record<string, unknown> = {}) {
    setSaving(true);
    try {
      const r = await api.patch(`/resumes/${rv.id}`, { content: draft, ...extra });
      setRv({ ...rv, ...r });
      setDirty(false);
      toast(r.match?.edit_warnings?.length ? "Saved — review the fabrication guard warnings" : "CV saved", r.match?.edit_warnings?.length ? "err" : "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  }
  async function changeTemplate(t: string) {
    const r = await api.patch(`/resumes/${rv.id}`, { template: t });
    setRv({ ...rv, ...r });
  }
  async function genLetter() {
    setBusy("letter");
    try {
      const l = await api.post("/cover-letters/generate", { candidate_id: rv.candidate_id, job_id: rv.job_id });
      setLetterId(l.id);
      toast(`Cover letter v${l.version} generated`);
    } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  }
  async function saveLetter(status?: string) {
    const l = await api.patch(`/cover-letters/${letter.id}`, { body: letterBody, ...(status ? { status } : {}) });
    setLetter(l);
    toast(status ? "Cover letter marked reviewed" : "Cover letter saved");
  }
  async function createApplication(allow_duplicate = false) {
    setBusy("app");
    setErr(null);
    try {
      if (dirty) await save();
      const a = await api.post("/applications", { candidate_id: rv.candidate_id, job_id: rv.job_id, resume_version_id: rv.id, cover_letter_id: letter?.id ?? null, allow_duplicate });
      toast("Application prepared");
      router.push(`/applications/${a.id}`);
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) setDup(e.detail?.duplicate_id ?? null);
      setErr(e.message);
    } finally { setBusy(null); }
  }

  const tabs = [
    { id: "compare", label: "Compare", icon: Columns2 },
    { id: "edit", label: "Edit sections", icon: PencilLine },
    { id: "preview", label: "Preview", icon: Eye },
  ] as const;

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-lg font-semibold text-navy-900">CV v{rv.version} — {rv.job_title} @ {rv.company}</h2>
              <Badge tone={rv.status === "draft" ? "amber" : "teal"}>{rv.status.replace(/_/g, " ")}</Badge>
              {dirty && <Badge tone="blue">Unsaved edits</Badge>}
            </div>
            <div className="text-xs text-navy-500">{rv.content.header.name} · generated by {rv.engine}</div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={rv.template} onChange={(e) => changeTemplate(e.target.value)} className="w-52" aria-label="Template">
              {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </Select>
            <Button variant="secondary" size="sm" onClick={() => openPdf(`/resumes/${rv.id}/preview`)}><Eye className="h-3.5 w-3.5" />PDF preview</Button>
            <Button variant="secondary" size="sm" onClick={() => download(`/resumes/${rv.id}/download?format=pdf`)}><Download className="h-3.5 w-3.5" />PDF</Button>
            <Button variant="secondary" size="sm" onClick={() => download(`/resumes/${rv.id}/download?format=docx`)}><FileDown className="h-3.5 w-3.5" />DOCX</Button>
            <Button size="sm" onClick={() => save()} loading={saving} disabled={!dirty}><Save className="h-3.5 w-3.5" />Save</Button>
            {rv.status === "draft" && <Button size="sm" variant="teal" onClick={() => save({ status: "reviewed" })}><CheckCircle2 className="h-3.5 w-3.5" />Mark reviewed</Button>}
          </div>
        </div>
        {tpl && <p className="mt-2 text-xs text-navy-400">{tpl.name}: {tpl.description}</p>}
        {rv.match?.engine_fallback && <div className="mt-3"><AIFallbackNotice what="CV written" reason={rv.match.engine_fallback} /></div>}
      </Card>

      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <div>
          <div className="mb-3 inline-flex rounded-lg border border-navy-200 bg-white p-0.5">
            {tabs.map(({ id, label, icon: Icon }) => (
              <button key={id} onClick={() => setTab(id)} className={cx("flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm", tab === id ? "bg-navy-800 text-white" : "text-navy-600 hover:bg-navy-50")}>
                <Icon className="h-3.5 w-3.5" />{label}
              </button>
            ))}
          </div>
          {tab === "compare" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <div><div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-navy-500">Original (candidate record)</div><ResumeView c={rv.original} compact /></div>
              <div><div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-teal-700">Tailored for this JD</div><ResumeView c={draft} template={tpl} highlight={rv.match?.matched_skills} compact /></div>
            </div>
          )}
          {tab === "edit" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card><ResumeEditor value={draft} onChange={(c) => { setDraft(c); setDirty(true); }} /></Card>
              <div className="lg:sticky lg:top-4 lg:self-start"><ResumeView c={draft} template={tpl} highlight={rv.match?.matched_skills} compact /></div>
            </div>
          )}
          {tab === "preview" && <div className="mx-auto max-w-3xl"><ResumeView c={draft} template={tpl} /></div>}
        </div>

        <div className="space-y-4">
          <Card title="Match & gaps"><MatchPanel match={rv.match} analysis={rv.job?.analysis} /></Card>
          <Card title="Cover letter" actions={letter && <Badge tone={letter.status === "draft" ? "amber" : "teal"}>v{letter.version} · {letter.status}</Badge>}>
            {!letter ? (
              <div className="text-sm text-navy-500">
                <p>No cover letter for this job yet.</p>
                <Button className="mt-3" variant="secondary" size="sm" onClick={genLetter} loading={busy === "letter"}><Sparkles className="h-3.5 w-3.5" />Generate cover letter</Button>
              </div>
            ) : (
              <div className="space-y-2">
                <Textarea rows={12} value={letterBody} onChange={(e) => setLetterBody(e.target.value)} className="text-[13px] leading-relaxed" />
                {letter.warnings?.length > 0 && (
                  <ul className="list-disc rounded-lg bg-amber-50 p-2 pl-6 text-xs text-amber-900">{letter.warnings.map((w: any, i: number) => <li key={i}>{typeof w === "string" ? w : w.message || JSON.stringify(w)}</li>)}</ul>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => saveLetter()}><Save className="h-3.5 w-3.5" />Save</Button>
                  {letter.status === "draft" && <Button size="sm" variant="teal" onClick={() => saveLetter("reviewed")}>Mark reviewed</Button>}
                  <Button size="sm" variant="secondary" onClick={() => download(`/cover-letters/${letter.id}/download?format=pdf`)}><Mail className="h-3.5 w-3.5" />PDF</Button>
                  <Button size="sm" variant="secondary" onClick={() => download(`/cover-letters/${letter.id}/download?format=docx`)}>DOCX</Button>
                  <Button size="sm" variant="ghost" onClick={genLetter} loading={busy === "letter"}>Regenerate</Button>
                </div>
              </div>
            )}
          </Card>
          <Card title="Next step">
            <p className="text-sm text-navy-600">Create an application record with this CV{letter ? " and cover letter" : ""}. You will review the checklist and submit through the employer&apos;s official portal.</p>
            <ErrorBox error={err} />
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="teal" onClick={() => createApplication(false)} loading={busy === "app"}><Send className="h-4 w-4" />Prepare application</Button>
              {dup && <>
                <Button variant="secondary" onClick={() => router.push(`/applications/${dup}`)}>Open #{dup}</Button>
                <Button variant="ghost" onClick={() => createApplication(true)}>Create anyway</Button>
              </>}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Bot, CheckCircle2, Circle, ExternalLink, FileText, Lock, MessageSquareText, Plus, Send, ShieldCheck, Trash2 } from "lucide-react";
import { api, ApiError, download } from "@/lib/api";
import { APP_STATUS, fmtDate } from "@/lib/format";
import { Check } from "@/components/CandidateForm";
import { MatchPanel } from "@/components/Resume";
import { Badge, Button, Card, ErrorBox, Field, Input, PageHeader, Select, Spinner, StatusBadge, Textarea, toast, useLoad } from "@/components/ui";

const POST_SUBMIT = ["pending", "interview", "rejected", "offer"];
const SOURCE: Record<string, { label: string; tone: any }> = {
  candidate_profile: { label: "From candidate record", tone: "teal" },
  generated_from_profile: { label: "Drafted from profile", tone: "blue" },
  needs_confirmation: { label: "Needs candidate confirmation", tone: "red" },
  executive_confirmed: { label: "Confirmed by executive", tone: "teal" },
};

export default function ApplicationPage() {
  const { id } = useParams<{ id: string }>();
  const { data: a, error, setData } = useLoad(() => api.get(`/applications/${id}`), [id]);
  const { data: replies, reload: reloadReplies } = useLoad(() => api.get(`/insights/applications/${id}/replies`), [id]);
  const [answers, setAnswers] = useState<any[]>([]);
  const [notes, setNotes] = useState("");
  const [evidence, setEvidence] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState<{ msg: string; missing?: string[] } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [failReason, setFailReason] = useState("");
  const [newQ, setNewQ] = useState("");
  const [replyText, setReplyText] = useState("");
  const [applySuggestion, setApplySuggestion] = useState(true);
  const [interviewAt, setInterviewAt] = useState("");
  const [interviewNotes, setInterviewNotes] = useState("");
  const [placementFee, setPlacementFee] = useState("");

  useEffect(() => {
    if (a) {
      setAnswers(a.answers || []);
      setNotes(a.notes || "");
      setInterviewAt(a.interview_at ? a.interview_at.slice(0, 16) : "");
      setInterviewNotes(a.interview_notes || "");
      setPlacementFee(a.placement_fee || "");
    }
  }, [a]);
  if (error) return <ErrorBox error={error} />;
  if (!a) return <Spinner />;

  const submitted = !!a.date_submitted;
  const run = async (key: string, fn: () => Promise<any>, ok?: string) => {
    setBusy(key);
    setErr(null);
    try {
      const r = await fn();
      if (r && r.id === a.id) setData(r);
      if (ok) toast(ok);
    } catch (e: any) {
      setErr({ msg: e.message, missing: e instanceof ApiError ? e.missing : undefined });
    } finally { setBusy(null); }
  };
  const patch = (body: any, ok?: string) => run("patch", () => api.patch(`/applications/${a.id}`, body), ok);

  async function draftAnswers() {
    await run("answers", async () => {
      const qs = answers.length ? answers.map((x) => x.question) : undefined;
      const r = await api.post(`/applications/${a.id}/answers`, { questions: qs });
      setAnswers(r);
      return api.get(`/applications/${a.id}`);
    }, "Answers drafted from verified candidate data");
  }
  function submitManual() {
    const fd = new FormData();
    fd.append("evidence", evidence);
    if (file) fd.append("file", file);
    return run("submit", () => api.upload(`/applications/${a.id}/submit-manual`, fd), "Submission recorded with evidence");
  }
  async function logReply() {
    if (!replyText.trim()) return;
    setBusy("reply");
    try {
      const r = await api.post(`/insights/applications/${a.id}/replies`, { text: replyText, apply_suggestion: applySuggestion });
      toast(`Reply classified: ${r.classification}${r.applied_status ? ` (status → ${r.status})` : ""}`);
      setReplyText("");
      reloadReplies();
      setData(await api.get(`/applications/${a.id}`));
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(null); }
  }

  const checklist = Object.entries(a.checklist as Record<string, { label: string; ok: boolean; auto: boolean }>);
  const done = checklist.filter(([, v]) => v.ok).length;

  return (
    <>
      <PageHeader title={`${a.job_title} · ${a.company}`}
        subtitle={<>Application #{a.id} for <Link href={`/candidates/${a.candidate_id}`} className="font-medium text-teal-700">{a.candidate_name}</Link> · prepared {fmtDate(a.date_prepared, true)} by {a.executive_name}</>}
        actions={<>
          <StatusBadge status={a.status} />
          {a.application_url && <a href={a.application_url} target="_blank" rel="noreferrer"><Button variant="secondary"><ExternalLink className="h-4 w-4" />Employer application page</Button></a>}
        </>} />

      {a.duplicate_of_id && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          Possible duplicate of <Link href={`/applications/${a.duplicate_of_id}`} className="font-medium underline">application #{a.duplicate_of_id}</Link> (same candidate and employer/job reference/URL). It cannot be submitted while the duplicate check fails.
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-[1fr_400px]">
        <div className="space-y-4">
          <Card title="Documents">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <Field label="Tailored CV">
                  <Select value={a.resume_version_id || ""} disabled={submitted} onChange={(e) => patch({ resume_version_id: Number(e.target.value) }, "CV updated")}>
                    <option value="" disabled>Select a CV version</option>
                    {a.resume_versions.map((r: any) => <option key={r.id} value={r.id}>v{r.version} · {r.job_title} @ {r.company} ({r.score ?? "–"}%)</option>)}
                  </Select>
                </Field>
                {a.resume && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Badge tone={a.resume.status === "draft" ? "amber" : "teal"}>{a.resume.status.replace(/_/g, " ")}</Badge>
                    <Button size="sm" variant="secondary" onClick={() => download(`/resumes/${a.resume.id}/download?format=pdf`)}>PDF</Button>
                    <Button size="sm" variant="secondary" onClick={() => download(`/resumes/${a.resume.id}/download?format=docx`)}>DOCX</Button>
                    <Link href={`/builder?candidate=${a.candidate_id}&job=${a.job_id}&resume=${a.resume.id}`}><Button size="sm" variant="ghost"><FileText className="h-3.5 w-3.5" />Review / edit</Button></Link>
                  </div>
                )}
              </div>
              <div>
                <Field label="Cover letter">
                  <Select value={a.cover_letter_id || ""} disabled={submitted} onChange={(e) => patch({ cover_letter_id: Number(e.target.value) }, "Cover letter updated")}>
                    <option value="">None</option>
                    {a.cover_letters.map((l: any) => <option key={l.id} value={l.id}>v{l.version} · {l.job_title} @ {l.company}</option>)}
                  </Select>
                </Field>
                {a.cover_letter && (
                  <div className="mt-2 flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => download(`/cover-letters/${a.cover_letter.id}/download?format=pdf`)}>PDF</Button>
                    <Button size="sm" variant="secondary" onClick={() => download(`/cover-letters/${a.cover_letter.id}/download?format=docx`)}>DOCX</Button>
                  </div>
                )}
              </div>
            </div>
            {a.job?.analysis?.required_documents && <p className="mt-3 text-xs text-navy-500">Employer asks for: {a.job.analysis.required_documents.join(", ")}</p>}
          </Card>

          <Card title="Application questions" actions={!submitted && <Button size="sm" variant="secondary" onClick={draftAnswers} loading={busy === "answers"}><MessageSquareText className="h-3.5 w-3.5" />{answers.length ? "Re-draft" : "Draft standard answers"}</Button>}>
            {!answers.length ? <p className="text-sm text-navy-400">No answers drafted. Answers are built only from the candidate record; anything not on record is marked for candidate confirmation.</p> : (
              <div className="space-y-4">
                {answers.map((x, i) => {
                  const s = SOURCE[x.source] || { label: x.source, tone: "slate" };
                  return (
                    <div key={i}>
                      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-navy-900">{x.question}</span>
                        <span className="flex items-center gap-1"><Badge tone={s.tone}>{s.label}</Badge>
                          {!submitted && <button aria-label="Remove question" onClick={() => setAnswers(answers.filter((_, j) => j !== i))} className="p-1 text-navy-300 hover:text-red-600"><Trash2 className="h-3.5 w-3.5" /></button>}</span>
                      </div>
                      <Textarea rows={2} disabled={submitted} value={x.answer}
                        onChange={(e) => setAnswers(answers.map((r, j) => j === i ? { ...r, answer: e.target.value, source: e.target.value.includes("[NEEDS") ? r.source : "executive_confirmed", verified: !e.target.value.includes("[NEEDS") } : r))} />
                    </div>
                  );
                })}
              </div>
            )}
            {!submitted && (
              <div className="mt-4 flex flex-wrap gap-2">
                <Input className="max-w-md flex-1" placeholder="Add an employer-specific question…" value={newQ} onChange={(e) => setNewQ(e.target.value)} />
                <Button size="sm" variant="ghost" disabled={!newQ.trim()} onClick={() => { setAnswers([...answers, { question: newQ.trim(), answer: "[NEEDS CANDIDATE CONFIRMATION]", source: "needs_confirmation", verified: false }]); setNewQ(""); }}><Plus className="h-3.5 w-3.5" />Add</Button>
                <Button size="sm" onClick={() => patch({ answers }, "Answers saved")} loading={busy === "patch"}>Save answers</Button>
              </div>
            )}
          </Card>

          <Card title="Job description">
            <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap font-sans text-sm text-navy-700">{a.job?.description}</pre>
          </Card>
          {a.resume?.match && <Card title="Match & gaps"><MatchPanel match={a.resume.match} analysis={a.job?.analysis} /></Card>}
        </div>

        <div className="space-y-4">
          <Card title={`Pre-submission checklist · ${done}/${checklist.length}`}>
            <ul className="space-y-2.5">
              {checklist.map(([k, v]) => (
                <li key={k} className="flex items-start gap-2.5 text-sm">
                  {v.auto ? (v.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-600" /> : <Circle className="mt-0.5 h-4 w-4 shrink-0 text-red-500" />) : (
                    <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-navy-300 text-teal-500" checked={v.ok} disabled={submitted}
                      aria-label={v.label} onChange={(e) => patch({ checklist: { [k]: e.target.checked } })} />
                  )}
                  <span className={v.ok ? "text-navy-700" : "text-navy-900"}>{v.label}{v.auto && <span className="ml-1 text-xs text-navy-400">(automatic)</span>}</span>
                </li>
              ))}
            </ul>
            {!a.checklist_complete && !submitted && <p className="mt-3 text-xs text-navy-500">All items must be complete before the application can be marked submitted.</p>}
          </Card>

          {!submitted ? (
            <Card title="Submit">
              <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm text-navy-600">
                <li>Open the employer&apos;s official application page.</li>
                <li>Upload the reviewed CV and cover letter; paste verified answers.</li>
                <li>Complete any CAPTCHA, OTP or account step as a human — the platform never bypasses these.</li>
                <li>Record the confirmation below.</li>
              </ol>
              <Field label="Confirmation reference or email text"><Textarea rows={3} value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="e.g. Confirmation email received – reference APP-123456" /></Field>
              <div className="mt-2"><Field label="Screenshot / PDF / EML (optional)"><input type="file" accept=".png,.jpg,.jpeg,.webp,.pdf,.txt,.eml" onChange={(e) => setFile(e.target.files?.[0] || null)} className="text-sm" /></Field></div>
              <ErrorBox error={err?.msg} missing={err?.missing} />
              <Button className="mt-3 w-full" variant="teal" onClick={submitManual} loading={busy === "submit"} disabled={!a.checklist_complete}><Send className="h-4 w-4" />Record submission</Button>

              <div className="mt-4 rounded-lg border border-navy-100 p-3 text-sm">
                <div className="flex items-center gap-2 font-medium text-navy-900"><Bot className="h-4 w-4 text-navy-500" />Controlled automation</div>
                {a.automation.available ? (
                  a.automation.enabled ? (
                    <>
                      <p className="mt-1 text-xs text-navy-500">{a.automation.channel} permits API submissions. Rate-limited and fully audited; marked Applied only on a confirmation ID.</p>
                      <Button className="mt-2" size="sm" variant="secondary" disabled={!a.checklist_complete} loading={busy === "auto"}
                        onClick={() => run("auto", () => api.post(`/applications/${a.id}/submit-automated`), "Submitted via approved integration")}>Submit via {a.automation.channel}</Button>
                    </>
                  ) : <p className="mt-1 flex items-center gap-1.5 text-xs text-navy-500"><Lock className="h-3 w-3" />An approved channel exists but automation is disabled by the administrator.</p>
                ) : <p className="mt-1 text-xs text-navy-500">No approved integration for this employer. Submit through the official portal.</p>}
              </div>

              <div className="mt-4 border-t border-navy-100 pt-4">
                <Field label="Mark as failed"><Input value={failReason} onChange={(e) => setFailReason(e.target.value)} placeholder="Reason, e.g. vacancy closed" /></Field>
                <Button className="mt-2" size="sm" variant="secondary" disabled={!failReason.trim()} onClick={() => patch({ status: "failed", failure_reason: failReason }, "Marked failed")}>Mark failed</Button>
              </div>
            </Card>
          ) : (
            <Card title="Submission">
              <div className="flex items-start gap-2 text-sm">
                <ShieldCheck className="mt-0.5 h-4 w-4 text-teal-600" />
                <div>
                  <div className="font-medium text-navy-900">Submitted {fmtDate(a.date_submitted, true)}</div>
                  <div className="text-navy-600">{a.submission_method?.replace(/_/g, " ")}</div>
                  <div className="mt-1 rounded bg-navy-50 px-2 py-1 text-xs text-navy-700">{a.submission_evidence}</div>
                  {a.evidence_file && <div className="mt-1 text-xs text-navy-500">Evidence file stored securely.</div>}
                </div>
              </div>
              <div className="mt-4">
                <Field label="Update outcome">
                  <Select value={a.status} onChange={(e) => patch({ status: e.target.value }, "Status updated")}>
                    {["applied", ...POST_SUBMIT].map((s) => <option key={s} value={s} disabled={s === "applied"}>{APP_STATUS[s].label}</option>)}
                  </Select>
                </Field>
              </div>
              {(a.status === "interview" || a.status === "offer") && (
                <div className="mt-4 space-y-2.5 border-t border-navy-100 pt-3">
                  <Field label="Interview date & time"><Input type="datetime-local" value={interviewAt} onChange={(e) => setInterviewAt(e.target.value)} /></Field>
                  <Field label="Interview details / meeting link"><Textarea rows={2} value={interviewNotes} onChange={(e) => setInterviewNotes(e.target.value)} placeholder="Teams/Zoom link, interviewer name, location…" /></Field>
                  {a.status === "offer" && <Field label="Placement salary / agency fee"><Input value={placementFee} onChange={(e) => setPlacementFee(e.target.value)} placeholder="e.g. £35,000 / 15% fee" /></Field>}
                  <Button size="sm" variant="secondary" loading={busy === "patch"}
                    onClick={() => patch({ interview_at: interviewAt ? new Date(interviewAt).toISOString() : null, interview_notes: interviewNotes || null, placement_fee: placementFee || null }, "Interview / placement details saved")}>
                    Save details
                  </Button>
                </div>
              )}
              <ErrorBox error={err?.msg} />
            </Card>
          )}
          {a.failure_reason && <Card title="Failure reason"><p className="text-sm text-red-700">{a.failure_reason}</p></Card>}

          <Card title="Employer replies">
            <div className="space-y-2">
              <Textarea rows={3} value={replyText} onChange={(e) => setReplyText(e.target.value)} placeholder="Paste an employer reply email to auto-classify (interview invite, rejection, holding reply)…" />
              <Check label="Automatically update status from reply" checked={applySuggestion} onChange={setApplySuggestion} />
              <Button size="sm" variant="secondary" disabled={!replyText.trim()} loading={busy === "reply"} onClick={logReply}>Log &amp; classify reply</Button>
            </div>
            {(replies as any[] | null)?.length ? (
              <ul className="mt-3 space-y-2 border-t border-navy-100 pt-3 text-xs">
                {(replies as any[]).map((r) => (
                  <li key={r.id} className="rounded bg-navy-50 p-2">
                    <div className="flex items-center justify-between font-medium text-navy-800">
                      <span>{r.classification.replace(/_/g, " ")}</span>
                      <span className="text-navy-400">{fmtDate(r.created_at, true)}</span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-navy-600">{r.text}</p>
                  </li>
                ))}
              </ul>
            ) : null}
          </Card>

          <Card title="Notes">
            <Textarea rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} />
            <Button className="mt-2" size="sm" variant="secondary" onClick={() => patch({ notes }, "Notes saved")}>Save notes</Button>
          </Card>
        </div>
      </div>
    </>
  );
}

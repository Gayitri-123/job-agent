"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Download, FileText, KeyRound, Mail, ShieldAlert, Sparkles, Star, Trash2, Upload } from "lucide-react";
import { api, download } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, timeAgo } from "@/lib/format";
import { AgentProfileCard } from "@/components/AgentProfileCard";
import { CandidateDraft, CandidateForm, mergeParsed } from "@/components/CandidateForm";
import { Badge, Button, Card, cx, Empty, ErrorBox, Input, Modal, PageHeader, ScoreBadge, Spinner, StatusBadge, Table, Td, Th, toast, useLoad } from "@/components/ui";

const TABS = ["Profile", "Job Agent", "Documents", "Applications", "History"] as const;

export default function CandidatePage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const router = useRouter();
  const { data: c, error, reload } = useLoad(() => api.get(`/candidates/${id}`), [id]);
  const { data: history } = useLoad(() => api.get(`/candidates/${id}/history`), [id]);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Profile");
  const [draft, setDraft] = useState<CandidateDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [parsed, setParsed] = useState<any>(null);
  const [uploading, setUploading] = useState(false);
  const [erase, setErase] = useState(false);
  const [confirmName, setConfirmName] = useState("");
  const [formKey, setFormKey] = useState(0);
  const [portalOpen, setPortalOpen] = useState(false);
  const [portalPw, setPortalPw] = useState("");
  const [portalBusy, setPortalBusy] = useState(false);
  const [portalErr, setPortalErr] = useState<string | null>(null);

  useEffect(() => { if (c) setDraft(c); }, [c]);

  if (error) return <ErrorBox error={error} />;
  if (!c || !draft) return <Spinner />;

  async function save() {
    setSaving(true);
    try {
      const { resume_files, resume_versions, cover_letters, applications, ...rest } = draft as any;
      const allowed = ["full_name", "email", "phone", "location", "headline", "profile_summary", "education", "experience", "skills", "certifications",
        "preferred_titles", "preferred_locations", "desired_salary", "employment_type", "work_authorisation", "notice_period", "status",
        "consent_processing", "consent_applications", "candidate_can_view_documents", "approval_required"];
      await api.patch(`/candidates/${id}`, Object.fromEntries(allowed.map((k) => [k, rest[k]])));
      toast("Profile saved");
      reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  }

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setUploading(true);
    try {
      const fd = new FormData();
      Array.from(files).forEach((f) => fd.append("files", f));
      const r = await api.upload(`/candidates/${id}/resumes`, fd);
      setParsed(r.parsed);
      toast(`${r.files.length} file(s) uploaded`);
      reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setUploading(false); }
  }

  async function parseFile(fid: number) {
    setParsed(await api.post(`/candidates/${id}/resumes/${fid}/parse`));
  }

  async function doErase() {
    await api.del(`/candidates/${id}`);
    toast("Candidate permanently erased");
    router.replace("/candidates");
  }

  async function savePortalLogin(e: React.FormEvent) {
    e.preventDefault();
    setPortalBusy(true);
    setPortalErr(null);
    try {
      await api.post(`/candidates/${id}/portal-account`, { password: portalPw });
      toast(`Portal login ready for ${c.email}`);
      setPortalOpen(false);
      setPortalPw("");
      reload();
    } catch (err: any) {
      setPortalErr(err.message);
    } finally {
      setPortalBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={c.full_name}
        subtitle={<>{c.headline || "—"} · {c.location || "—"} · {c.email} · Executive: {c.assigned_executive_name || "Unassigned"}</>}
        actions={<>
          <Link href={`/builder?candidate=${c.id}`}><Button variant="teal" disabled={!c.consent_processing}><Sparkles className="h-4 w-4" />Tailor CV to a JD</Button></Link>
          <Button variant="secondary" onClick={() => { setPortalErr(null); setPortalPw(""); setPortalOpen(true); }}><KeyRound className="h-4 w-4" />{c.user_id ? "Reset portal login" : "Enable portal login"}</Button>
          {(user?.role === "super_admin" || user?.role === "manager") && <Button variant="secondary" onClick={() => download(`/candidates/${c.id}/export`, `candidate-${c.id}-data-export.json`)}><Download className="h-4 w-4" />Export data (SAR)</Button>}
          {user?.role === "super_admin" && <Button variant="secondary" onClick={() => setErase(true)}><Trash2 className="h-4 w-4" />Erase (GDPR)</Button>}
        </>} />

      {c.deletion_requested_at && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <ShieldAlert className="h-4 w-4" />The candidate requested erasure on {fmtDate(c.deletion_requested_at)}. A Super Admin must action this without undue delay (UK GDPR Art. 17).
        </div>
      )}
      {!c.consent_processing && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          No data-processing consent recorded. CV generation and applications are blocked until consent is recorded in the profile below.
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <MiniStat label="Original resumes" value={c.resume_files.length} />
        <MiniStat label="Tailored CVs" value={c.resume_versions.length} />
        <MiniStat label="Cover letters" value={c.cover_letters.length} />
        <MiniStat label="Applications" value={c.applications.length} />
      </div>

      <div className="mb-4 flex gap-1 border-b border-navy-100">
        {TABS.map((t) => (
          <button key={t} onClick={() => setTab(t)} className={cx("-mb-px border-b-2 px-4 py-2 text-sm font-medium", tab === t ? "border-teal-500 text-navy-900" : "border-transparent text-navy-500 hover:text-navy-800")}>{t}</button>
        ))}
      </div>

      {tab === "Profile" && (
        <Card actions={<Button onClick={save} loading={saving}>Save profile</Button>} title={<>Candidate record <span className="font-normal text-navy-400">· consent recorded {fmtDate(c.consent_recorded_at)}</span></>}>
          <CandidateForm key={formKey} value={draft} onChange={setDraft} />
          <div className="mt-6 flex justify-end"><Button onClick={save} loading={saving}>Save profile</Button></div>
        </Card>
      )}

      {tab === "Job Agent" && <AgentProfileCard candidateId={c.id} />}

      {tab === "Documents" && (
        <div className="space-y-4">
          <Card title="Original resumes" actions={
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-navy-200 bg-white px-2.5 py-1.5 text-xs font-medium text-navy-800 hover:bg-navy-50">
              <Upload className="h-3.5 w-3.5" />{uploading ? "Uploading…" : "Upload resumes"}
              <input type="file" multiple accept=".pdf,.docx,.txt" className="hidden" onChange={(e) => upload(e.target.files)} />
            </label>}>
            {!c.resume_files.length ? <Empty title="No original resume uploaded">PDF, DOCX or TXT, up to 10 MB each.</Empty> : (
              <ul className="divide-y divide-navy-50">
                {c.resume_files.map((f: any) => (
                  <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <div className="flex items-center gap-2 text-sm font-medium text-navy-900"><FileText className="h-4 w-4 text-navy-400" />{f.filename}{f.is_primary && <Badge tone="teal">Primary</Badge>}</div>
                      <div className="text-xs text-navy-400">{fmtDate(f.created_at, true)}</div>
                    </div>
                    <div className="flex gap-2">
                      {!f.is_primary && <Button size="sm" variant="ghost" onClick={async () => { await api.post(`/candidates/${id}/resumes/${f.id}/primary`); reload(); }}><Star className="h-3.5 w-3.5" />Make primary</Button>}
                      <Button size="sm" variant="secondary" onClick={() => parseFile(f.id)}>Parse</Button>
                      <Button size="sm" variant="secondary" onClick={() => download(`/candidates/${id}/resumes/${f.id}/download`, f.filename)}><Download className="h-3.5 w-3.5" /></Button>
                      <Button size="sm" variant="ghost" aria-label="Delete resume" onClick={async () => { await api.del(`/candidates/${id}/resumes/${f.id}`); toast("Resume removed"); reload(); }}><Trash2 className="h-3.5 w-3.5 text-red-600" /></Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {parsed && (
              <div className="mt-4 rounded-lg border border-teal-200 bg-teal-50/60 p-4 text-sm">
                <div className="font-medium text-navy-900">Parsed from CV ({parsed.engine})</div>
                <p className="mt-1 text-navy-600">Found {parsed.skills?.length || 0} skills, {parsed.experience?.length || 0} roles, {parsed.education?.length || 0} qualifications. Applying fills only empty profile fields; review before saving.</p>
                <div className="mt-2 flex gap-2">
                  <Button size="sm" variant="teal" onClick={() => { setDraft(mergeParsed(draft, parsed)); setFormKey(formKey + 1); setParsed(null); setTab("Profile"); }}>Apply to empty fields</Button>
                  <Button size="sm" variant="ghost" onClick={() => setParsed(null)}>Dismiss</Button>
                </div>
              </div>
            )}
          </Card>

          <Card title="Tailored CV versions" pad={false}>
            {!c.resume_versions.length ? <Empty title="No tailored CVs yet" /> : (
              <Table head={<><Th>Version</Th><Th>Job</Th><Th>Template</Th><Th>Match</Th><Th>Status</Th><Th>Created</Th><Th /></>}>
                {c.resume_versions.slice(0, 50).map((r: any) => (
                  <tr key={r.id}>
                    <Td className="font-medium">v{r.version}</Td>
                    <Td>{r.job_title}<div className="text-xs text-navy-500">{r.company}</div></Td>
                    <Td className="text-navy-600">{r.template}</Td>
                    <Td><ScoreBadge score={r.score} /></Td>
                    <Td><Badge tone={r.status === "draft" ? "amber" : "teal"}>{r.status.replace(/_/g, " ")}</Badge></Td>
                    <Td className="text-xs text-navy-500">{fmtDate(r.created_at, true)}</Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="ghost" onClick={() => download(`/resumes/${r.id}/download?format=pdf`)}>PDF</Button>
                      <Button size="sm" variant="ghost" onClick={() => download(`/resumes/${r.id}/download?format=docx`)}>DOCX</Button>
                      <Link href={`/builder?candidate=${c.id}&job=${r.job_id}&resume=${r.id}`} className="ml-2 text-sm font-medium text-teal-600">Open</Link>
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>

          <Card title="Cover letters" pad={false}>
            {!c.cover_letters.length ? <Empty title="No cover letters yet" /> : (
              <Table head={<><Th>Version</Th><Th>Job</Th><Th>Status</Th><Th>Created</Th><Th /></>}>
                {c.cover_letters.slice(0, 50).map((l: any) => (
                  <tr key={l.id}>
                    <Td className="font-medium">v{l.version}</Td>
                    <Td>{l.job_title}<div className="text-xs text-navy-500">{l.company}</div></Td>
                    <Td><Badge tone={l.status === "draft" ? "amber" : "teal"}>{l.status}</Badge></Td>
                    <Td className="text-xs text-navy-500">{fmtDate(l.created_at, true)}</Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="ghost" onClick={() => download(`/cover-letters/${l.id}/download?format=pdf`)}><Mail className="h-3.5 w-3.5" />PDF</Button>
                      <Button size="sm" variant="ghost" onClick={() => download(`/cover-letters/${l.id}/download?format=docx`)}>DOCX</Button>
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>
      )}

      {tab === "Applications" && (
        <Card pad={false}>
          {!c.applications.length ? <Empty title="No applications yet" /> : (
            <Table head={<><Th>Role</Th><Th>Status</Th><Th>Executive</Th><Th>Prepared</Th><Th>Submitted</Th><Th /></>}>
              {c.applications.map((a: any) => (
                <tr key={a.id}>
                  <Td><div className="font-medium">{a.job_title}</div><div className="text-xs text-navy-500">{a.company}</div></Td>
                  <Td><StatusBadge status={a.status} /></Td>
                  <Td className="text-navy-600">{a.executive_name}</Td>
                  <Td className="text-xs text-navy-500">{fmtDate(a.date_prepared, true)}</Td>
                  <Td className="text-xs text-navy-500">{fmtDate(a.date_submitted, true)}</Td>
                  <Td className="text-right"><Link href={`/applications/${a.id}`} className="text-sm font-medium text-teal-600">Open</Link></Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      )}

      {tab === "History" && (
        <Card pad={false}>
          <ul className="divide-y divide-navy-50">
            {(history as any[] | null)?.map((h) => (
              <li key={h.id} className="flex items-start justify-between gap-4 px-5 py-3">
                <div><div className="text-sm text-navy-800">{h.summary || h.action}</div><div className="text-xs text-navy-400">{h.action} · {h.user_name}</div></div>
                <span className="whitespace-nowrap text-xs text-navy-400" title={fmtDate(h.created_at, true)}>{timeAgo(h.created_at)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Modal open={portalOpen} onClose={() => setPortalOpen(false)} title={c.user_id ? "Reset candidate portal login" : "Enable candidate portal login"}>
        <form onSubmit={savePortalLogin} className="space-y-3">
          <p className="text-sm text-navy-600">Set a portal password for <b>{c.email}</b> so {c.full_name} can sign in at <code className="rounded bg-navy-50 px-1">/portal</code> to upload resumes, give consent, and approve tailored CVs.</p>
          <Input type="password" minLength={8} required placeholder="Temporary password (8+ characters)" value={portalPw} onChange={(e) => setPortalPw(e.target.value)} />
          <ErrorBox error={portalErr} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setPortalOpen(false)}>Cancel</Button>
            <Button type="submit" variant="teal" loading={portalBusy} disabled={portalPw.length < 8}>Save login</Button>
          </div>
        </form>
      </Modal>

      <Modal open={erase} onClose={() => setErase(false)} title="Permanently erase candidate">
        <p className="text-sm text-navy-700">This deletes {c.full_name}&apos;s profile, uploaded resumes, generated CVs, cover letters, applications and evidence files. Only an anonymised audit entry is kept. This cannot be undone.</p>
        <p className="mt-3 text-sm text-navy-700">Type the candidate&apos;s full name to confirm.</p>
        <Input className="mt-2" value={confirmName} onChange={(e) => setConfirmName(e.target.value)} />
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setErase(false)}>Cancel</Button>
          <Button variant="danger" disabled={confirmName !== c.full_name} onClick={doErase}>Erase permanently</Button>
        </div>
      </Modal>
    </>
  );
}

const MiniStat = ({ label, value }: { label: string; value: number }) => (
  <div className="rounded-xl border border-navy-100 bg-white px-4 py-3 shadow-card">
    <div className="text-xs text-navy-500">{label}</div>
    <div className="text-xl font-semibold tabular-nums text-navy-900">{value}</div>
  </div>
);

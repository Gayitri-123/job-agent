"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckCircle2, Download, KeyRound, LogOut, Plane, Send, ShieldAlert, Trash2, Upload } from "lucide-react";
import { api, download } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, splitList } from "@/lib/format";
import { Check } from "@/components/CandidateForm";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, ScoreBadge, Select, Spinner, StatusBadge, Table, Td, Th, toast, useLoad } from "@/components/ui";

export default function Portal() {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  useEffect(() => { if (!loading && (!user || user.role !== "candidate")) router.replace("/login"); }, [user, loading, router]);
  const { data: me, reload } = useLoad(() => (user?.role === "candidate" ? api.get("/portal/me") : Promise.resolve(null)), [user?.id]);
  const { data: jobs, reload: reloadJobs } = useLoad(() => (user?.role === "candidate" ? api.get("/portal/jobs") : Promise.resolve(null)), [user?.id]);
  const [form, setForm] = useState<any>(null);
  const [consent, setConsent] = useState({ consent_processing: false, consent_applications: false, consent_auto_apply: false });
  const [delOpen, setDelOpen] = useState(false);
  const [pwOpen, setPwOpen] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwErr, setPwErr] = useState<string | null>(null);
  const [pwBusy, setPwBusy] = useState(false);
  useEffect(() => {
    if (!me) return;
    setForm({ headline: me.headline || "", skills: (me.skills || []).join(", "), phone: me.phone || "", location: me.location || "", preferred_titles: me.preferred_titles.join(", "), preferred_locations: me.preferred_locations.join(", "),
      desired_salary: me.desired_salary || "", employment_type: me.employment_type, notice_period: me.notice_period || "", work_authorisation: me.work_authorisation || "" });
    setConsent({ consent_processing: me.consent_processing, consent_applications: me.consent_applications, consent_auto_apply: !!me.consent_auto_apply });
  }, [me]);

  if (!me || !form) return <Spinner />;
  const submitted = me.applications.filter((a: any) => a.date_submitted).length;

  async function saveProfile() {
    try {
      await api.patch("/portal/me", { ...form, skills: splitList(form.skills), preferred_titles: splitList(form.preferred_titles), preferred_locations: splitList(form.preferred_locations) });
      toast("Details updated");
      reload();
    } catch (e: any) { toast(e.message, "err"); }
  }
  async function saveConsent() {
    try {
      await api.post("/portal/consent", consent);
      toast("Consent preferences saved");
      reload();
    } catch (e: any) { toast(e.message, "err"); }
  }
  async function upload(files: FileList | null) {
    if (!files?.length) return;
    try {
      const fd = new FormData();
      Array.from(files).forEach((f) => fd.append("files", f));
      await api.upload(`/candidates/${me.id}/resumes`, fd);
      toast("CV uploaded. Your details were filled from it, please check them below.");
      reload(); reloadJobs();
    } catch (e: any) { toast(e.message, "err"); }
  }
  async function changePw(e: React.FormEvent) {
    e.preventDefault();
    setPwBusy(true); setPwErr(null);
    try {
      await api.post("/auth/change-password", { current_password: curPw, new_password: newPw });
      toast("Password updated");
      setPwOpen(false); setCurPw(""); setNewPw("");
    } catch (e: any) { setPwErr(e.message); } finally { setPwBusy(false); }
  }

  return (
    <div className="min-h-screen">
      <header className="bg-navy-900 text-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-4">
          <div className="flex items-center gap-2 font-semibold"><span className="grid h-8 w-8 place-items-center rounded-lg bg-teal-500"><Plane className="h-4 w-4" /></span>Candidate portal</div>
          <div className="flex items-center gap-4">
            <button onClick={() => { setPwErr(null); setPwOpen(true); }} className="flex items-center gap-1.5 text-sm text-navy-200 hover:text-white"><KeyRound className="h-4 w-4" />Password</button>
            <button onClick={logout} className="flex items-center gap-1.5 text-sm text-navy-200 hover:text-white"><LogOut className="h-4 w-4" />Sign out</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-5xl space-y-4 px-4 py-6">
        <div>
          <h1 className="text-2xl font-semibold text-navy-900">Hello, {me.full_name.split(" ")[0]}</h1>
          <p className="text-sm text-navy-500">Your recruiter: {me.assigned_executive_name || "being assigned"} · {submitted} application(s) submitted on your behalf</p>
        </div>

        {(!me.resume_files.length || !me.preferred_titles.length) && (
          <div className="rounded-lg border border-teal-200 bg-teal-50/70 px-4 py-3 text-sm text-navy-800">
            <div className="font-semibold text-teal-900">Complete your profile to get matched with UK roles</div>
            <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-xs text-navy-700">
              <li>Upload your CV (PDF, DOCX or TXT) under <b>My original resume</b> — your skills, job title, location and work history are filled in automatically; then just check them.</li>
              <li>Fill in your <b>Preferred job titles</b>, <b>Preferred locations</b>, <b>Employment type (Full-time / Part-time)</b>, and <b>Right to work</b> under <b>My details</b>, then click <b>Save</b>.</li>
              <li>Review <b>Consent &amp; privacy</b> if you want Job Agent to apply automatically.</li>
            </ol>
          </div>
        )}

        {me.deletion_requested_at && (
          <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"><ShieldAlert className="h-4 w-4" />You requested deletion of your data on {fmtDate(me.deletion_requested_at)}. The agency will action this and confirm.</div>
        )}

        <Card title="Application progress" pad={false}>
          {!me.applications.length ? <Empty title="No applications yet" /> : (
            <Table head={<><Th>Role</Th><Th>Status</Th><Th>Prepared</Th><Th>Submitted</Th></>}>
              {me.applications.map((a: any) => (
                <tr key={a.id}><Td><div className="font-medium">{a.job_title}</div><div className="text-xs text-navy-500">{a.company}</div></Td><Td><StatusBadge status={a.status} /></Td><Td className="text-xs text-navy-500">{fmtDate(a.date_prepared)}</Td><Td className="text-xs text-navy-500">{fmtDate(a.date_submitted)}</Td></tr>
              ))}
            </Table>
          )}
        </Card>

        {me.candidate_can_view_documents && (
          <Card title="CVs prepared for you" pad={false}>
            {!me.resume_versions.length ? <Empty title="No tailored CVs yet" /> : (
              <Table head={<><Th>Job</Th><Th>Match</Th><Th>Status</Th><Th /></>}>
                {me.resume_versions.slice(0, 30).map((r: any) => (
                  <tr key={r.id}>
                    <Td><div className="font-medium">{r.job_title}</div><div className="text-xs text-navy-500">{r.company} · v{r.version}</div></Td>
                    <Td><ScoreBadge score={r.score} /></Td>
                    <Td>{r.status === "candidate_approved" ? <Badge tone="teal"><CheckCircle2 className="h-3 w-3" />Approved by you</Badge> : <Badge tone="amber">{r.status}</Badge>}</Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="ghost" onClick={() => download(`/resumes/${r.id}/download?format=pdf`)}><Download className="h-3.5 w-3.5" />PDF</Button>
                      {me.approval_required && r.status !== "candidate_approved" && (
                        <Button size="sm" variant="teal" onClick={async () => { await api.post(`/resumes/${r.id}/approve`); toast("CV approved"); reload(); }}>Approve</Button>
                      )}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          <Card title="My details" actions={<Button size="sm" onClick={saveProfile}>Save</Button>}>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Current job title"><Input value={form.headline} onChange={(e) => setForm({ ...form, headline: e.target.value })} /></Field>
              <Field label="Skills (comma separated)"><Input value={form.skills} onChange={(e) => setForm({ ...form, skills: e.target.value })} /></Field>
              <Field label="Phone"><Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
              <Field label="Location"><Input value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} /></Field>
              <Field label="Preferred job titles"><Input value={form.preferred_titles} onChange={(e) => setForm({ ...form, preferred_titles: e.target.value })} /></Field>
              <Field label="Preferred locations"><Input value={form.preferred_locations} onChange={(e) => setForm({ ...form, preferred_locations: e.target.value })} /></Field>
              <Field label="Desired salary"><Input value={form.desired_salary} onChange={(e) => setForm({ ...form, desired_salary: e.target.value })} /></Field>
              <Field label="Employment type">
                <Select value={form.employment_type} onChange={(e) => setForm({ ...form, employment_type: e.target.value })}><option value="full_time">Full-time</option><option value="part_time">Part-time</option><option value="either">Either</option></Select>
              </Field>
              <Field label="Notice period"><Input value={form.notice_period} onChange={(e) => setForm({ ...form, notice_period: e.target.value })} /></Field>
              <Field label="Right to work in the UK"><Input value={form.work_authorisation} onChange={(e) => setForm({ ...form, work_authorisation: e.target.value })} /></Field>
            </div>
          </Card>

          <div className="space-y-4">
            <Card title="My original resume">
              <ul className="mb-3 space-y-1.5 text-sm">
                {me.resume_files.map((f: any) => (
                  <li key={f.id} className="flex items-center justify-between gap-2">
                    <span className="truncate">{f.filename}</span>
                    <span className="flex shrink-0 items-center gap-1">
                      <span className="text-xs text-navy-400">{fmtDate(f.created_at)}</span>
                      <button type="button" aria-label="Download resume" onClick={() => download(`/candidates/${me.id}/resumes/${f.id}/download`, f.filename)} className="rounded p-1 text-navy-500 hover:bg-navy-50 hover:text-navy-900"><Download className="h-3.5 w-3.5" /></button>
                      <button type="button" aria-label="Delete resume" onClick={async () => { await api.del(`/candidates/${me.id}/resumes/${f.id}`); toast("Resume removed"); reload(); }} className="rounded p-1 text-navy-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-3.5 w-3.5" /></button>
                    </span>
                  </li>
                ))}
              </ul>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-navy-200 px-3 py-2 text-sm font-medium text-navy-800 hover:bg-navy-50">
                <Upload className="h-4 w-4" />Upload new resume<input type="file" accept=".pdf,.docx,.txt" className="hidden" onChange={(e) => upload(e.target.files)} />
              </label>
            </Card>
            <Card title="Consent & privacy" actions={<Button size="sm" onClick={saveConsent}>Save</Button>}>
              <div className="space-y-2">
                <Check label="I consent to the agency processing my personal data to find suitable roles." checked={consent.consent_processing} onChange={(v) => setConsent({ ...consent, consent_processing: v })} />
                <Check label="I consent to the agency submitting applications on my behalf." checked={consent.consent_applications} onChange={(v) => setConsent({ ...consent, consent_applications: v, consent_auto_apply: v && consent.consent_auto_apply })} />
                <Check label="I consent to the agency's Job Agent finding jobs and sending applications for me automatically, within the daily limit the agency sets." checked={consent.consent_auto_apply} disabled={!consent.consent_applications} onChange={(v) => setConsent({ ...consent, consent_auto_apply: v })} />
                <p className="text-xs text-navy-500">Last recorded {fmtDate(me.consent_recorded_at, true)}. Withdrawing consent stops new CVs and applications immediately.</p>
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => download("/portal/export", "my-data-export.json")}><Download className="h-3.5 w-3.5" />Download my data</Button>
                {!me.deletion_requested_at && (
                  <Button size="sm" variant="secondary" onClick={() => setDelOpen(true)}><ShieldAlert className="h-3.5 w-3.5" />Request deletion of my data</Button>
                )}
              </div>
            </Card>
          </div>
        </div>
        <Card title="Matched UK jobs for you" pad={false}>
          {!(jobs as any[] | null)?.length ? <Empty title="No open jobs matched yet" /> : (
            <Table head={<><Th>Role</Th><Th>Location</Th><Th>Match</Th><Th /></>}>
              {(jobs as any[]).map((j) => (
                <tr key={j.id}>
                  <Td><div className="font-medium">{j.title}</div><div className="text-xs text-navy-500">{j.company}{j.salary ? ` · ${j.salary}` : ""}</div></Td>
                  <Td className="text-xs text-navy-600">{j.location || "UK"}</Td>
                  <Td><ScoreBadge score={j.score} /></Td>
                  <Td className="text-right">
                    {j.already_requested ? <Badge tone="teal">Requested</Badge> : (
                      <Button size="sm" variant="teal" disabled={!me.consent_processing}
                        onClick={async () => { await api.post(`/portal/jobs/${j.id}/request`); toast("Application requested for recruiter review"); reload(); reloadJobs(); }}>
                        <Send className="h-3.5 w-3.5" />Request apply
                      </Button>
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </main>
      <Modal open={pwOpen} onClose={() => setPwOpen(false)} title="Change password">
        <form onSubmit={changePw} className="space-y-3">
          <Field label="Current password"><Input type="password" required value={curPw} onChange={(e) => setCurPw(e.target.value)} /></Field>
          <Field label="New password" hint="At least 8 characters"><Input type="password" required minLength={8} value={newPw} onChange={(e) => setNewPw(e.target.value)} /></Field>
          <ErrorBox error={pwErr} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setPwOpen(false)}>Cancel</Button>
            <Button type="submit" variant="teal" loading={pwBusy}>Update password</Button>
          </div>
        </form>
      </Modal>
      <Modal open={delOpen} onClose={() => setDelOpen(false)} title="Request data deletion">
        <p className="text-sm text-navy-700">Under UK GDPR you can ask us to erase your personal data. We will stop all processing and delete your profile, resumes, generated documents and application records. This cannot be undone.</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDelOpen(false)}>Cancel</Button>
          <Button variant="danger" onClick={async () => { await api.post("/portal/deletion-request"); setDelOpen(false); toast("Deletion request sent"); reload(); }}>Request deletion</Button>
        </div>
      </Modal>
    </div>
  );
}

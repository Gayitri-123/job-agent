"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { Plus, ShieldAlert, Upload, UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import { isManager, useAuth } from "@/lib/auth";
import { timeAgo } from "@/lib/format";
import { blankCandidate, CandidateDraft, CandidateForm, mergeParsed } from "@/components/CandidateForm";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner, Table, Td, Th, toast, useLoad } from "@/components/ui";

export default function Candidates() {
  const { user } = useAuth();
  const mgr = isManager(user);
  const router = useRouter();
  const [q, setQ] = useState("");
  const [skill, setSkill] = useState("");
  const [exec, setExec] = useState("");
  const [sel, setSel] = useState<number[]>([]);
  const [assignTo, setAssignTo] = useState("");
  const [creating, setCreating] = useState(false);

  const qs = useMemo(() => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    if (skill) p.set("skill", skill);
    if (exec === "none") p.set("unassigned", "true");
    else if (exec) p.set("executive_id", exec);
    return p.toString();
  }, [q, skill, exec]);
  const { data, loading, reload } = useLoad(() => api.get(`/candidates?${qs}`), [qs]);
  const { data: skills } = useLoad(() => api.get("/candidates/skills"), []);
  const { data: execs } = useLoad(() => api.get("/users/executives"), []);

  async function assign() {
    if (!sel.length) return;
    await api.post("/candidates/assign", { executive_id: assignTo ? Number(assignTo) : null, candidate_ids: sel });
    toast(`${sel.length} candidate(s) reassigned`);
    setSel([]);
    reload();
  }

  return (
    <>
      <PageHeader title="Candidates" subtitle={data ? `${data.total} candidate${data.total === 1 ? "" : "s"}${mgr ? "" : " assigned to you"}` : undefined}
        actions={<Button variant="teal" onClick={() => setCreating(true)}><Plus className="h-4 w-4" />Add candidate</Button>} />

      <Card pad={false}>
        <div className="grid gap-2 border-b border-navy-100 p-4 sm:grid-cols-3">
          <Input placeholder="Search name, email, title, location…" value={q} onChange={(e) => setQ(e.target.value)} />
          <Select value={skill} onChange={(e) => setSkill(e.target.value)}>
            <option value="">Any skill</option>
            {(skills as any[] | null)?.map((s) => <option key={s.skill} value={s.skill}>{s.skill} ({s.count})</option>)}
          </Select>
          {mgr && (
            <Select value={exec} onChange={(e) => setExec(e.target.value)}>
              <option value="">All executives</option>
              <option value="none">Unassigned</option>
              {(execs as any[] | null)?.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
            </Select>
          )}
        </div>
        {mgr && sel.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-navy-100 bg-teal-50/60 px-4 py-2.5 text-sm">
            <span className="font-medium text-navy-800">{sel.length} selected</span>
            <Select className="w-56" value={assignTo} onChange={(e) => setAssignTo(e.target.value)}>
              <option value="">Unassign</option>
              {(execs as any[] | null)?.map((x) => <option key={x.id} value={x.id}>Assign to {x.full_name}</option>)}
            </Select>
            <Button size="sm" onClick={assign}><UserPlus className="h-3.5 w-3.5" />Apply</Button>
          </div>
        )}
        {loading && !data ? <Spinner /> : !data?.items.length ? <Empty title="No candidates found" /> : (
          <Table head={<>
            {mgr && <Th><input type="checkbox" aria-label="Select all" checked={sel.length === data.items.length} onChange={(e) => setSel(e.target.checked ? data.items.map((c: any) => c.id) : [])} /></Th>}
            <Th>Candidate</Th><Th>Skills</Th><Th>Preferences</Th><Th>Executive</Th><Th>Applications</Th><Th>Consent</Th><Th>Updated</Th>
          </>}>
            {data.items.map((c: any) => (
              <tr key={c.id} className="cursor-pointer hover:bg-navy-50/50" onClick={() => router.push(`/candidates/${c.id}`)}>
                {mgr && <Td><input type="checkbox" aria-label={`Select ${c.full_name}`} checked={sel.includes(c.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel(e.target.checked ? [...sel, c.id] : sel.filter((x) => x !== c.id))} /></Td>}
                <Td>
                  <Link href={`/candidates/${c.id}`} className="font-medium text-navy-900 hover:text-teal-600" onClick={(e) => e.stopPropagation()}>{c.full_name}</Link>
                  <div className="text-xs text-navy-500">{c.headline || "—"} · {c.location || "—"}</div>
                </Td>
                <Td><div className="flex max-w-xs flex-wrap gap-1">{c.skills.slice(0, 4).map((s: string) => <Badge key={s} tone="navy">{s}</Badge>)}{c.skills.length > 4 && <span className="text-xs text-navy-400">+{c.skills.length - 4}</span>}</div></Td>
                <Td className="text-xs text-navy-600">{c.preferred_titles.slice(0, 2).join(", ") || "—"}<div className="text-navy-400">{c.preferred_locations.join(", ")}</div></Td>
                <Td className="text-navy-600">{c.assigned_executive_name || <Badge tone="amber">Unassigned</Badge>}</Td>
                <Td className="tabular-nums">{c.applications}</Td>
                <Td>
                  {c.deletion_requested_at ? <Badge tone="red"><ShieldAlert className="h-3 w-3" />Erasure requested</Badge>
                    : c.consent_processing && c.consent_applications ? <Badge tone="teal">Full</Badge>
                    : c.consent_processing ? <Badge tone="amber">Processing only</Badge> : <Badge tone="red">Missing</Badge>}
                </Td>
                <Td className="whitespace-nowrap text-xs text-navy-500">{timeAgo(c.updated_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <NewCandidate open={creating} onClose={() => setCreating(false)} execs={(execs as any[]) || []} mgr={mgr}
        onCreated={(id) => { setCreating(false); router.push(`/candidates/${id}`); }} />
    </>
  );
}

function NewCandidate({ open, onClose, onCreated, execs, mgr }: { open: boolean; onClose: () => void; onCreated: (id: number) => void; execs: any[]; mgr: boolean }) {
  const [draft, setDraft] = useState<CandidateDraft>({ ...blankCandidate });
  const [files, setFiles] = useState<FileList | null>(null);
  const [execId, setExecId] = useState("");
  const [portalPw, setPortalPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const [reading, setReading] = useState(false);
  const [filled, setFilled] = useState<string | null>(null);

  // As soon as a CV is chosen, read it and pre-fill the empty fields below.
  async function onPick(list: FileList | null) {
    setFiles(list);
    setFilled(null);
    if (!list?.length) return;
    setReading(true);
    setErr(null);
    try {
      const fd = new FormData();
      fd.append("file", list[0]);
      const parsed = await api.upload("/candidates/parse-cv", fd);
      setDraft((d) => mergeParsed(d, parsed));
      setFormKey((k) => k + 1);
      setFilled(`Filled from ${list[0].name}: ${parsed.skills?.length || 0} skills, ${parsed.experience?.length || 0} roles. Please review before saving.`);
    } catch (e: any) {
      setErr("Could not read the CV: " + e.message + " You can still fill the form by hand.");
    } finally { setReading(false); }
  }

  // The record is created first, then the CV is uploaded and parsed; parsed values only fill empty fields.
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const c = await api.post("/candidates", { ...draft, portal_password: portalPw || null, assigned_executive_id: mgr ? (execId ? Number(execId) : null) : undefined });
      if (files?.length) {
        const fd = new FormData();
        Array.from(files).forEach((f) => fd.append("files", f));
        const up = await api.upload(`/candidates/${c.id}/resumes`, fd);
        if (up.parsed) {
          const merged = mergeParsed(draft, up.parsed);
          if (JSON.stringify(merged) !== JSON.stringify(draft)) await api.patch(`/candidates/${c.id}`, merged);
        }
      }
      toast("Candidate created");
      setDraft({ ...blankCandidate });
      setPortalPw("");
      setFormKey(formKey + 1);
      onCreated(c.id);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Add candidate" wide>
      <form onSubmit={save} className="space-y-5">
        <div className="rounded-lg border border-dashed border-teal-300 bg-teal-50/50 p-4">
          <div className="flex items-center gap-2 text-sm font-medium text-navy-800"><Upload className="h-4 w-4 text-teal-600" />Original resume(s)</div>
          <p className="mt-1 text-xs text-navy-500">PDF, DOCX or TXT. Choose a file and the form below is filled in automatically — just review it.</p>
          <input type="file" multiple accept=".pdf,.docx,.txt" className="mt-2 text-sm" onChange={(e) => onPick(e.target.files)} />
          {reading && <p className="mt-2 text-xs text-teal-700">Extracting details from CV…</p>}
          {filled && <p className="mt-2 text-xs text-teal-700">{filled}</p>}
        </div>
        {mgr && (
          <Select value={execId} onChange={(e) => setExecId(e.target.value)}>
            <option value="">Leave unassigned</option>
            {execs.map((x) => <option key={x.id} value={x.id}>Assign to {x.full_name}</option>)}
          </Select>
        )}
        <Field label="Candidate login password (optional)" hint="Set an 8+ character password to create their email & password portal login immediately, or leave blank.">
          <Input type="password" minLength={8} value={portalPw} onChange={(e) => setPortalPw(e.target.value)} placeholder="Optional portal password (8+ characters)" />
        </Field>
        <CandidateForm key={formKey} value={draft} onChange={setDraft} />
        <ErrorBox error={err} />
        <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}>Create candidate</Button></div>
      </form>
    </Modal>
  );
}

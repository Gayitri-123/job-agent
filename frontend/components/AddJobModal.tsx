"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Check } from "@/components/CandidateForm";
import { Button, ErrorBox, Field, Input, Modal, Textarea, toast } from "@/components/ui";

const EMPTY = { url: "", title: "", company: "", location: "", salary: "", description: "" };

/** Paste a UK job found on LinkedIn, Indeed, Totaljobs, CV-Library or any other site; Job Agent prepares applications for the chosen candidates. */
export function AddJobModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState(EMPTY);
  const [cands, setCands] = useState<any[]>([]);
  const [chosen, setChosen] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [fetching, setFetching] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    api.get("/candidates?limit=200").then((d) => setCands((d.items || d).filter((c: any) => c.status === "active" && c.consent_applications)));
  }, [open]);
  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });

  async function fetchUrl() {
    if (!f.url.trim()) return;
    setFetching(true); setErr(null);
    try {
      const r = await api.post("/jobs/import-url", { url: f.url.trim() });
      setF((prev) => ({
        ...prev,
        title: prev.title || r.title || "",
        company: prev.company || r.company || "",
        location: prev.location || r.location || "",
        salary: prev.salary || r.salary || "",
        description: prev.description || r.description || "",
      }));
      toast("Job details fetched from URL — please review");
    } catch (e: any) { setErr(e.message); } finally { setFetching(false); }
  }

  async function submit() {
    setBusy(true); setErr(null);
    try {
      const r = await api.post("/agent/import", { ...f, salary: f.salary || null, candidate_ids: chosen });
      toast(`Prepared ${r.tasks.length} application(s). They're in "Apply by hand" or "Awaiting approval".`);
      setF(EMPTY); setChosen([]); onDone(); onClose();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  return (
    <Modal open={open} onClose={onClose} title="Add a job you found" wide>
      <p className="mb-4 text-sm text-navy-500">For UK jobs on LinkedIn, Indeed, Totaljobs, CV-Library, Job Today or any site without an open API. Paste the details and choose candidates: the agent automatically detects the source, scores the match, and writes a tailored CV and cover letter for each. If the advert lists an application email, it queues for email sending; otherwise you apply on the site and record the confirmation.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Job link" hint="e.g. LinkedIn, Totaljobs, CV-Library, Indeed or employer URL">
          <div className="flex gap-2">
            <Input value={f.url} onChange={set("url")} placeholder="https://" />
            <Button type="button" size="sm" variant="secondary" onClick={fetchUrl} loading={fetching} disabled={!f.url.trim()}>Fetch</Button>
          </div>
        </Field>
        <Field label="Job title"><Input value={f.title} onChange={set("title")} /></Field>
        <Field label="Company"><Input value={f.company} onChange={set("company")} /></Field>
        <Field label="Location (UK)" hint="Town or city, or Remote (UK)"><Input value={f.location} onChange={set("location")} /></Field>
        <Field label="Salary (optional)"><Input value={f.salary} onChange={set("salary")} /></Field>
      </div>
      <div className="mt-3"><Field label="Job description" hint="Copy the full advert text from the site."><Textarea rows={8} value={f.description} onChange={set("description")} /></Field></div>
      <div className="mt-4">
        <div className="mb-1 text-xs font-medium text-navy-600">Prepare applications for ({chosen.length} chosen)</div>
        <div className="grid max-h-48 gap-1.5 overflow-y-auto rounded-lg border border-navy-100 p-3 sm:grid-cols-2">
          {cands.map((c) => (
            <Check key={c.id} label={<>{c.full_name} <span className="text-navy-400">· {c.headline || "—"}</span></>} checked={chosen.includes(c.id)}
              onChange={(v) => setChosen(v ? [...chosen, c.id] : chosen.filter((x) => x !== c.id))} />
          ))}
          {!cands.length && <span className="text-sm text-navy-400">No candidates with consent to applications.</span>}
        </div>
      </div>
      <div className="mt-3"><ErrorBox error={err} /></div>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="teal" onClick={submit} loading={busy} disabled={!f.title || !f.company || !f.location || f.description.length < 40 || !chosen.length}>Prepare applications</Button>
      </div>
    </Modal>
  );
}

"use client";
import { Plus, Trash2 } from "lucide-react";
import { splitList } from "@/lib/format";
import { Button, Field, Input, Select, Textarea } from "./ui";

export type Exp = { title: string; company: string; location?: string; start: string; end: string; bullets: string[] };
export type Edu = { qualification: string; institution: string; start?: string; end?: string; grade?: string };
export type Cert = { name: string; issuer?: string; year?: string };

export const blankCandidate = {
  full_name: "", email: "", phone: "", location: "", headline: "", profile_summary: "",
  skills: [] as string[], preferred_titles: [] as string[], preferred_locations: [] as string[],
  desired_salary: "", employment_type: "full_time", work_authorisation: "", notice_period: "",
  experience: [] as Exp[], education: [] as Edu[], certifications: [] as Cert[],
  consent_processing: false, consent_applications: false, candidate_can_view_documents: true, approval_required: false,
  status: "active",
};
export type CandidateDraft = typeof blankCandidate & Record<string, any>;

/** Every field the agency records about a candidate, all editable. Facts entered here are the only
 *  source the AI may use – nothing in a tailored CV can go beyond this record. */
export function CandidateForm({ value, onChange }: { value: CandidateDraft; onChange: (v: CandidateDraft) => void }) {
  const set = (k: string, v: any) => onChange({ ...value, [k]: v });
  const txt = (k: string) => ({ value: value[k] ?? "", onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => set(k, e.target.value) });
  const list = (k: string) => ({ defaultValue: (value[k] || []).join(", "), onBlur: (e: React.FocusEvent<HTMLInputElement>) => set(k, splitList(e.target.value)) });
  const setRow = <T,>(k: string, i: number, patch: Partial<T>) => set(k, value[k].map((r: T, j: number) => (j === i ? { ...r, ...patch } : r)));
  const del = (k: string, i: number) => set(k, value[k].filter((_: unknown, j: number) => j !== i));

  return (
    <div className="space-y-6">
      <Section title="Contact & basics">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Full name *"><Input required {...txt("full_name")} /></Field>
          <Field label="Email *"><Input type="email" required {...txt("email")} /></Field>
          <Field label="Phone (encrypted)"><Input {...txt("phone")} /></Field>
          <Field label="Location"><Input {...txt("location")} /></Field>
          <Field label="Headline / current title"><Input {...txt("headline")} /></Field>
          <Field label="Status">
            <Select {...txt("status")}><option value="active">Active</option><option value="paused">Paused</option><option value="placed">Placed</option><option value="archived">Archived</option></Select>
          </Field>
        </div>
        <div className="mt-3"><Field label="Profile summary (from original CV)"><Textarea rows={3} {...txt("profile_summary")} /></Field></div>
      </Section>

      <Section title="Job preferences">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Preferred job titles" hint="Comma separated"><Input key={"pt" + value.preferred_titles.join()} {...list("preferred_titles")} /></Field>
          <Field label="Preferred UK locations" hint="Comma separated"><Input key={"pl" + value.preferred_locations.join()} {...list("preferred_locations")} /></Field>
          <Field label="Desired salary"><Input {...txt("desired_salary")} placeholder="£30,000 – £35,000" /></Field>
          <Field label="Employment type">
            <Select {...txt("employment_type")}><option value="full_time">Full-time</option><option value="part_time">Part-time</option><option value="either">Either</option></Select>
          </Field>
          <Field label="Notice period"><Input {...txt("notice_period")} /></Field>
          <Field label="Work authorisation (encrypted)" hint="Only where needed for applications"><Input {...txt("work_authorisation")} /></Field>
        </div>
      </Section>

      <Section title="Skills">
        <Field label="Skills" hint="Comma separated. Only list skills the candidate genuinely has – the AI will never add skills that are not here.">
          <Input key={"sk" + value.skills.join()} {...list("skills")} />
        </Field>
      </Section>

      <Section title="Work experience" action={<Button type="button" size="sm" variant="secondary" onClick={() => set("experience", [...value.experience, { title: "", company: "", location: "", start: "", end: "", bullets: [] }])}><Plus className="h-3.5 w-3.5" />Add role</Button>}>
        <div className="space-y-3">
          {value.experience.map((x: Exp, i: number) => (
            <div key={i} className="rounded-lg border border-navy-100 p-3">
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
                <Input placeholder="Job title" value={x.title} onChange={(e) => setRow<Exp>("experience", i, { title: e.target.value })} />
                <Input placeholder="Employer" value={x.company} onChange={(e) => setRow<Exp>("experience", i, { company: e.target.value })} />
                <Input placeholder="Location" value={x.location || ""} onChange={(e) => setRow<Exp>("experience", i, { location: e.target.value })} />
                <Input placeholder="Start (e.g. Mar 2022)" value={x.start} onChange={(e) => setRow<Exp>("experience", i, { start: e.target.value })} />
                <div className="flex gap-2">
                  <Input placeholder="End / Present" value={x.end} onChange={(e) => setRow<Exp>("experience", i, { end: e.target.value })} />
                  <Button type="button" variant="ghost" size="sm" onClick={() => del("experience", i)} aria-label="Remove role"><Trash2 className="h-4 w-4" /></Button>
                </div>
              </div>
              <Textarea className="mt-2" rows={3} placeholder="Achievements / responsibilities, one per line"
                value={(x.bullets || []).join("\n")} onChange={(e) => setRow<Exp>("experience", i, { bullets: e.target.value.split("\n") })}
                onBlur={(e) => setRow<Exp>("experience", i, { bullets: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) })} />
            </div>
          ))}
          {!value.experience.length && <p className="text-sm text-navy-400">No roles recorded.</p>}
        </div>
      </Section>

      <Section title="Education" action={<Button type="button" size="sm" variant="secondary" onClick={() => set("education", [...value.education, { qualification: "", institution: "", start: "", end: "", grade: "" }])}><Plus className="h-3.5 w-3.5" />Add</Button>}>
        <div className="space-y-2">
          {value.education.map((x: Edu, i: number) => (
            <div key={i} className="grid gap-2 sm:grid-cols-2 lg:grid-cols-[2fr_2fr_1fr_1fr_1fr_auto]">
              <Input placeholder="Qualification" value={x.qualification} onChange={(e) => setRow<Edu>("education", i, { qualification: e.target.value })} />
              <Input placeholder="Institution" value={x.institution} onChange={(e) => setRow<Edu>("education", i, { institution: e.target.value })} />
              <Input placeholder="Start" value={x.start || ""} onChange={(e) => setRow<Edu>("education", i, { start: e.target.value })} />
              <Input placeholder="End" value={x.end || ""} onChange={(e) => setRow<Edu>("education", i, { end: e.target.value })} />
              <Input placeholder="Grade" value={x.grade || ""} onChange={(e) => setRow<Edu>("education", i, { grade: e.target.value })} />
              <Button type="button" variant="ghost" size="sm" onClick={() => del("education", i)} aria-label="Remove"><Trash2 className="h-4 w-4" /></Button>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Certifications" action={<Button type="button" size="sm" variant="secondary" onClick={() => set("certifications", [...value.certifications, { name: "", issuer: "", year: "" }])}><Plus className="h-3.5 w-3.5" />Add</Button>}>
        <div className="space-y-2">
          {value.certifications.map((x: Cert, i: number) => (
            <div key={i} className="grid gap-2 sm:grid-cols-[3fr_2fr_1fr_auto]">
              <Input placeholder="Certification" value={x.name} onChange={(e) => setRow<Cert>("certifications", i, { name: e.target.value })} />
              <Input placeholder="Issuer" value={x.issuer || ""} onChange={(e) => setRow<Cert>("certifications", i, { issuer: e.target.value })} />
              <Input placeholder="Year" value={x.year || ""} onChange={(e) => setRow<Cert>("certifications", i, { year: e.target.value })} />
              <Button type="button" variant="ghost" size="sm" onClick={() => del("certifications", i)} aria-label="Remove"><Trash2 className="h-4 w-4" /></Button>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Consent & document settings (UK GDPR)">
        <div className="grid gap-2 sm:grid-cols-2">
          <Check label="Candidate consents to processing of their data" checked={value.consent_processing} onChange={(v) => set("consent_processing", v)} />
          <Check label="Candidate consents to applications made on their behalf" checked={value.consent_applications} onChange={(v) => set("consent_applications", v)} />
          <Check label="Candidate can view generated CVs in portal" checked={value.candidate_can_view_documents} onChange={(v) => set("candidate_can_view_documents", v)} />
          <Check label="Candidate must approve CVs before submission" checked={value.approval_required} onChange={(v) => set("approval_required", v)} />
        </div>
      </Section>
    </div>
  );
}

function Section({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-navy-900">{title}</h3>{action}
      </div>
      {children}
    </div>
  );
}

export function Check({ label, checked, onChange, disabled }: { label: React.ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className="flex items-start gap-2 text-sm text-navy-700">
      <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-navy-300 text-teal-500 focus:ring-teal-400" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

/** Merge parsed CV data into a draft without overwriting fields the executive already filled. */
export function mergeParsed(d: CandidateDraft, p: any): CandidateDraft {
  const out: any = { ...d };
  for (const k of ["full_name", "email", "phone", "location", "headline", "profile_summary", "notice_period", "work_authorisation"]) if (!out[k] && p[k]) out[k] = p[k];
  if (p.employment_type === "part_time" && out.employment_type === "full_time") out.employment_type = "part_time";
  for (const k of ["skills", "experience", "education", "certifications", "preferred_titles", "preferred_locations"]) if (!(out[k] || []).length && (p[k] || []).length) out[k] = p[k];
  return out;
}

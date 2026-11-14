"use client";
import { AlertTriangle, CheckCircle2, ShieldCheck, Trash2, XCircle } from "lucide-react";
import { cx, Badge, Button, Input, Textarea } from "./ui";

export type ResumeContent = {
  header: { name: string; email?: string; phone?: string; location?: string; headline?: string };
  summary?: string | null;
  skills: string[];
  experience: { title: string; company: string; location?: string; start?: string; end?: string; bullets: string[] }[];
  education: { qualification: string; institution: string; start?: string; end?: string; grade?: string }[];
  certifications: { name: string; issuer?: string; year?: string }[];
  additional?: string[];
};
export type Template = { id: string; name: string; description: string; order: string[] };

const SECTION_TITLE: Record<string, string> = {
  summary: "Professional Summary", skills: "Key Skills", experience: "Professional Experience",
  education: "Education", certifications: "Certifications", additional: "Additional Information",
};

/** HTML preview mirroring the PDF/DOCX templates (section order + accent). */
export function ResumeView({ c, template, highlight = [], compact }: { c: ResumeContent; template?: Template; highlight?: string[]; compact?: boolean }) {
  const order = template?.order || ["summary", "skills", "experience", "education", "certifications", "additional"];
  const plain = template?.id === "ats";
  const hl = highlight.map((h) => h.toLowerCase());
  const isHl = (s: string) => hl.some((h) => s.toLowerCase().includes(h));
  const heading = cx("mb-1.5 mt-4 border-b pb-0.5 text-[11px] font-bold uppercase tracking-wider", plain ? "border-black text-black" : "border-teal-400 text-navy-800");

  const sections: Record<string, React.ReactNode> = {
    summary: c.summary ? <p className="text-[12.5px] leading-relaxed">{c.summary}</p> : null,
    skills: c.skills?.length ? (
      <p className="text-[12.5px] leading-relaxed">
        {c.skills.map((s, i) => <span key={i}><span className={cx(!plain && isHl(s) && "rounded bg-teal-100 px-0.5")}>{s}</span>{i < c.skills.length - 1 ? " · " : ""}</span>)}
      </p>
    ) : null,
    experience: c.experience?.length ? c.experience.map((x, i) => (
      <div key={i} className="mb-2.5">
        <div className="flex flex-wrap justify-between gap-x-2 text-[12.5px]">
          <span><b>{x.title}</b> — {x.company}{x.location ? `, ${x.location}` : ""}</span>
          <span className="text-navy-500">{[x.start, x.end].filter(Boolean).join(" – ")}</span>
        </div>
        <ul className="mt-0.5 list-disc pl-4 text-[12.5px] leading-snug">
          {x.bullets.filter(Boolean).map((b, j) => <li key={j}>{b}</li>)}
        </ul>
      </div>
    )) : null,
    education: c.education?.length ? c.education.map((e, i) => (
      <div key={i} className="flex flex-wrap justify-between gap-x-2 text-[12.5px]">
        <span><b>{e.qualification}</b>{e.grade ? ` (${e.grade})` : ""} — {e.institution}</span>
        <span className="text-navy-500">{[e.start, e.end].filter(Boolean).join(" – ")}</span>
      </div>
    )) : null,
    certifications: c.certifications?.length ? (
      <ul className="list-disc pl-4 text-[12.5px]">{c.certifications.map((x, i) => <li key={i}>{x.name}{x.issuer ? ` — ${x.issuer}` : ""}{x.year ? ` (${x.year})` : ""}</li>)}</ul>
    ) : null,
    additional: c.additional?.length ? <ul className="list-disc pl-4 text-[12.5px]">{c.additional.map((x, i) => <li key={i}>{x}</li>)}</ul> : null,
  };

  return (
    <div className={cx("rounded-lg border border-navy-100 bg-white text-navy-900 shadow-sm", compact ? "p-5" : "p-8", plain && "font-serif")}>
      <div className={cx(plain ? "text-center" : "border-l-4 border-teal-500 pl-3")}>
        <div className={cx("text-xl font-bold", plain ? "text-black" : "text-navy-900")}>{c.header.name}</div>
        {c.header.headline && <div className="text-sm text-navy-600">{c.header.headline}</div>}
        <div className="mt-0.5 text-xs text-navy-500">{[c.header.location, c.header.phone, c.header.email].filter(Boolean).join("  |  ")}</div>
      </div>
      {order.map((k) => sections[k] ? <div key={k}><div className={heading}>{SECTION_TITLE[k]}</div>{sections[k]}</div> : null)}
    </div>
  );
}

/** Section-by-section editor. Facts (employers, dates, qualifications) stay editable but edits are
 *  re-checked against the candidate record by the backend guard on save. */
export function ResumeEditor({ value, onChange }: { value: ResumeContent; onChange: (c: ResumeContent) => void }) {
  const set = <K extends keyof ResumeContent>(k: K, v: ResumeContent[K]) => onChange({ ...value, [k]: v });
  const exp = value.experience || [];
  return (
    <div className="space-y-5 text-sm">
      <div>
        <Label>Headline</Label>
        <Input value={value.header.headline || ""} onChange={(e) => set("header", { ...value.header, headline: e.target.value })} />
      </div>
      <div>
        <Label>Professional summary</Label>
        <Textarea rows={5} value={value.summary || ""} onChange={(e) => set("summary", e.target.value)} />
      </div>
      <div>
        <Label>Key skills <span className="font-normal text-navy-400">(order = priority; one per line)</span></Label>
        <Textarea rows={5} value={(value.skills || []).join("\n")} onChange={(e) => set("skills", e.target.value.split("\n"))}
          onBlur={(e) => set("skills", e.target.value.split("\n").map((s) => s.trim()).filter(Boolean))} />
      </div>
      <div>
        <Label>Experience</Label>
        <div className="space-y-3">
          {exp.map((x, i) => (
            <div key={i} className="rounded-lg border border-navy-100 p-3">
              <div className="grid gap-2 sm:grid-cols-2">
                <Input value={x.title} placeholder="Title" onChange={(e) => set("experience", exp.map((r, j) => j === i ? { ...r, title: e.target.value } : r))} />
                <Input value={x.company} placeholder="Employer" onChange={(e) => set("experience", exp.map((r, j) => j === i ? { ...r, company: e.target.value } : r))} />
                <Input value={x.start || ""} placeholder="Start" onChange={(e) => set("experience", exp.map((r, j) => j === i ? { ...r, start: e.target.value } : r))} />
                <Input value={x.end || ""} placeholder="End" onChange={(e) => set("experience", exp.map((r, j) => j === i ? { ...r, end: e.target.value } : r))} />
              </div>
              <Textarea className="mt-2" rows={4} value={x.bullets.join("\n")}
                onChange={(e) => set("experience", exp.map((r, j) => j === i ? { ...r, bullets: e.target.value.split("\n") } : r))}
                onBlur={(e) => set("experience", exp.map((r, j) => j === i ? { ...r, bullets: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) } : r))} />
              <div className="mt-1 flex justify-end gap-1">
                <Button type="button" size="sm" variant="ghost" disabled={i === 0} onClick={() => { const n = [...exp]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; set("experience", n); }}>Move up</Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => set("experience", exp.filter((_, j) => j !== i))}><Trash2 className="h-3.5 w-3.5" />Remove</Button>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div>
        <Label>Additional information <span className="font-normal text-navy-400">(one per line)</span></Label>
        <Textarea rows={3} value={(value.additional || []).join("\n")} onChange={(e) => set("additional", e.target.value.split("\n"))}
          onBlur={(e) => set("additional", e.target.value.split("\n").map((s) => s.trim()).filter(Boolean))} />
      </div>
      <p className="flex items-start gap-2 rounded-lg bg-navy-50 p-3 text-xs text-navy-600">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-teal-600" />
        Education and certifications are copied from the candidate record and are edited on the candidate profile, so a tailored CV can never claim a qualification the candidate does not hold.
      </p>
    </div>
  );
}

const Label = ({ children }: { children: React.ReactNode }) => <div className="mb-1 text-xs font-semibold text-navy-700">{children}</div>;

/** Shown when OpenAI was configured but failed, so the built-in engine produced the output instead. */
export function AIFallbackNotice({ what, reason }: { what: string; reason?: string | null }) {
  if (!reason) return null;
  return (
    <div role="alert" className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <div><span className="font-semibold">{what} by the built-in engine — the AI provider was unavailable.</span> {reason} Regenerate once AI is working for an AI-written version.</div>
    </div>
  );
}

/** JD-vs-candidate analysis: matched skills, gaps (flagged, never filled in), guard warnings. */
export function MatchPanel({ match, analysis }: { match: any; analysis?: any }) {
  if (!match) return null;
  const warnings: any[] = [...(match.guard_warnings || []), ...(match.edit_warnings || [])];
  const gaps = [
    ...(match.missing_required || []).map((s: string) => ({ s, kind: "Required skill" })),
    ...(match.qualification_gaps || []).map((s: string) => ({ s, kind: "Required qualification" })),
  ];
  const nice = [...(match.missing_preferred || []), ...(match.qualification_preferred_gaps || [])];
  return (
    <div className="space-y-4 text-sm">
      <AIFallbackNotice what="JD analysed" reason={analysis?.engine_fallback} />
      <div className="flex items-center gap-4">
        <div className="relative grid h-16 w-16 place-items-center rounded-full" style={{ background: `conic-gradient(#0f9f8f ${match.score * 3.6}deg, #e3e9f3 0)` }}>
          <div className="grid h-12 w-12 place-items-center rounded-full bg-white text-sm font-semibold tabular-nums text-navy-900">{Math.round(match.score)}%</div>
        </div>
        <div className="text-navy-600">
          <div className="font-medium text-navy-900">JD match score</div>
          <div className="text-xs">
            {match.candidate_years != null && <>Candidate {match.candidate_years} yrs experience</>}
            {match.required_years != null && <> · JD asks {match.required_years}+ yrs</>}
          </div>
          {match.experience_gap && <Badge tone="amber">Experience below JD requirement</Badge>}
        </div>
      </div>
      <div>
        <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-navy-700"><CheckCircle2 className="h-3.5 w-3.5 text-teal-600" />Matched & evidenced</div>
        <div className="flex flex-wrap gap-1">{(match.matched_skills || []).map((s: string) => <Badge key={s} tone="teal">{s}</Badge>)}{!match.matched_skills?.length && <span className="text-xs text-navy-400">None</span>}</div>
      </div>
      <div>
        <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-navy-700"><XCircle className="h-3.5 w-3.5 text-red-600" />Gaps — flagged, not added to the CV</div>
        {gaps.length ? (
          <ul className="space-y-1">{gaps.map((g, i) => <li key={i} className="flex items-center gap-2"><Badge tone="red">{g.kind}</Badge><span className="text-navy-800">{g.s}</span></li>)}</ul>
        ) : <span className="text-xs text-navy-400">No essential gaps</span>}
        {nice.length > 0 && <div className="mt-2 text-xs text-navy-500">Desirable, not evidenced: {nice.join(", ")}</div>}
      </div>
      {(match.flags || []).length > 0 && (
        <ul className="list-disc space-y-0.5 pl-5 text-xs text-navy-600">{match.flags.map((f: string, i: number) => <li key={i}>{f}</li>)}</ul>
      )}
      {warnings.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
          <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-amber-800"><AlertTriangle className="h-3.5 w-3.5" />Fabrication guard</div>
          <ul className="list-disc space-y-0.5 pl-5 text-xs text-amber-900">{warnings.map((w, i) => <li key={i}>{typeof w === "string" ? w : w.message || JSON.stringify(w)}</li>)}</ul>
        </div>
      )}
      {analysis && (
        <details className="text-xs text-navy-600">
          <summary className="cursor-pointer font-semibold text-navy-700">JD analysis</summary>
          <dl className="mt-2 space-y-1.5">
            <Row k="Required skills" v={analysis.required_skills} />
            <Row k="Preferred skills" v={analysis.preferred_skills} />
            <Row k="Qualifications" v={analysis.qualifications_required} />
            <Row k="Keywords" v={analysis.keywords} />
            <Row k="Responsibilities" v={analysis.responsibilities} />
            <Row k="Documents" v={analysis.required_documents} />
            <div><dt className="inline font-medium">Seniority: </dt><dd className="inline">{analysis.seniority || "—"}</dd> · <dt className="inline font-medium">Experience: </dt><dd className="inline">{analysis.experience_years ? `${analysis.experience_years}+ yrs` : "—"}</dd></div>
            <div className="text-navy-400">Engine: {analysis.engine}</div>
          </dl>
        </details>
      )}
    </div>
  );
}
const Row = ({ k, v }: { k: string; v?: string[] }) => (v?.length ? <div><dt className="inline font-medium">{k}: </dt><dd className="inline">{v.join(", ")}</dd></div> : null);

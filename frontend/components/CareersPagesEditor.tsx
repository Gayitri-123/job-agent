"use client";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, Input, Select } from "@/components/ui";

type Board = { provider: string; slug: string; name?: string };
const PROVIDERS = [
  { id: "greenhouse", name: "Greenhouse", hint: "job-boards.greenhouse.io/<name>" },
  { id: "lever", name: "Lever", hint: "jobs.lever.co/<name>" },
  { id: "ashby", name: "Ashby", hint: "jobs.ashbyhq.com/<name>" },
  { id: "workable", name: "Workable", hint: "apply.workable.com/<name>" },
  { id: "smartrecruiters", name: "SmartRecruiters", hint: "jobs.smartrecruiters.com/<name>" },
  { id: "recruitee", name: "Recruitee", hint: "<name>.recruitee.com" },
];

/** Employers whose careers pages Job Agent reads (UK roles only). */
export function CareersPagesEditor({ value, onChange }: { value: Board[]; onChange: (v: Board[]) => void }) {
  const [results, setResults] = useState<Record<number, { busy?: boolean; text?: string; ok?: boolean }>>({});
  const update = (i: number, patch: Partial<Board>) => onChange(value.map((b, j) => (j === i ? { ...b, ...patch } : b)));

  async function test(i: number) {
    const b = value[i];
    setResults((r) => ({ ...r, [i]: { busy: true } }));
    try {
      const d = await api.get(`/agent/boards/test?provider=${encodeURIComponent(b.provider)}&slug=${encodeURIComponent(b.slug)}`);
      const eg = d.sample.slice(0, 2).map((s: any) => s.title).join("; ");
      setResults((r) => ({ ...r, [i]: { ok: true, text: `${d.uk_jobs} UK jobs now${eg ? `, e.g. ${eg}` : ""}` } }));
    } catch (e: any) {
      setResults((r) => ({ ...r, [i]: { ok: false, text: e.message } }));
    }
  }

  return (
    <div>
      <div className="mb-1 text-xs font-medium text-navy-600">Employers&apos; careers pages</div>
      <p className="mb-2 text-xs text-navy-400">Find the system and company name in the careers-page address, e.g. job-boards.greenhouse.io/<b>monzo</b> → Greenhouse, &quot;monzo&quot;. Only UK roles are used. Save settings after changes.</p>
      <div className="space-y-2">
        {value.map((b, i) => (
          <div key={i} className="rounded-lg border border-navy-100 p-2">
            <div className="grid gap-2 sm:grid-cols-[150px_1fr_1fr_auto]">
              <Select value={b.provider} onChange={(e) => update(i, { provider: e.target.value })} aria-label="Careers-page system">
                {PROVIDERS.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
              <Input value={b.slug} placeholder={PROVIDERS.find((p) => p.id === b.provider)?.hint} onChange={(e) => update(i, { slug: e.target.value.trim() })} aria-label="Company name in URL" />
              <Input value={b.name || ""} placeholder="Display name, e.g. Monzo" onChange={(e) => update(i, { name: e.target.value })} aria-label="Display name" />
              <div className="flex gap-1">
                <Button size="sm" variant="secondary" onClick={() => test(i)} loading={results[i]?.busy} disabled={!b.slug}>Test</Button>
                <Button size="sm" variant="ghost" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Remove"><Trash2 className="h-3.5 w-3.5" /></Button>
              </div>
            </div>
            {results[i]?.text && <div className="mt-1.5"><Badge tone={results[i].ok ? "teal" : "red"}>{results[i].text}</Badge></div>}
          </div>
        ))}
      </div>
      <Button size="sm" variant="secondary" className="mt-2" onClick={() => onChange([...value, { provider: "greenhouse", slug: "", name: "" }])}><Plus className="h-3.5 w-3.5" />Add employer</Button>
    </div>
  );
}

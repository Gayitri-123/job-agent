"use client";
import { useEffect, useState } from "react";
import { Bot, Play } from "lucide-react";
import { api } from "@/lib/api";
import { fmtDate, splitList } from "@/lib/format";
import { Check } from "@/components/CandidateForm";
import { Badge, Button, Card, Field, Input, Spinner, toast, useLoad } from "@/components/ui";

/** Per-candidate Job Agent settings: consent, on/off, search terms and limits. */
export function AgentProfileCard({ candidateId, onRun }: { candidateId: number; onRun?: () => void }) {
  const { data, setData } = useLoad(() => api.get(`/agent/candidates/${candidateId}`), [candidateId]);
  const [form, setForm] = useState<any>(null);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  useEffect(() => {
    if (data) setForm({ ...data, keywords: data.keywords.join(", "), locations: data.locations.join(", "),
      daily_cap: data.daily_cap ?? "", min_score: data.min_score ?? "" });
  }, [data]);
  if (!data || !form) return <Spinner />;

  async function save(patch: Record<string, unknown> = {}) {
    setSaving(true);
    try {
      const body = {
        consent_auto_apply: form.consent_auto_apply, enabled: form.enabled,
        keywords: splitList(form.keywords), locations: splitList(form.locations),
        daily_cap: form.daily_cap === "" ? null : Number(form.daily_cap),
        min_score: form.min_score === "" ? null : Number(form.min_score), ...patch,
      };
      setData(await api.put(`/agent/candidates/${candidateId}`, body));
      toast("Job Agent settings saved");
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  }

  async function runNow() {
    setRunning(true);
    try {
      await api.post("/agent/run", { candidate_id: candidateId });
      toast("Job Agent is searching for this candidate. Results appear on the Job Agent page.");
      onRun?.();
    } catch (e: any) { toast(e.message, "err"); } finally { setRunning(false); }
  }

  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  return (
    <Card title={<span className="flex items-center gap-2"><Bot className="h-4 w-4 text-teal-600" />Job Agent</span>}
      actions={<div className="flex gap-2">
        <Button size="sm" variant="secondary" onClick={runNow} loading={running} disabled={!data.enabled}><Play className="h-3.5 w-3.5" />Run now</Button>
        <Button size="sm" onClick={() => save()} loading={saving}>Save</Button>
      </div>}>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        {data.enabled && !data.not_eligible_reason
          ? <Badge tone="teal" dot>Active</Badge>
          : <Badge tone="slate" dot>Not running</Badge>}
        {data.not_eligible_reason && <span className="text-navy-500">{data.not_eligible_reason}</span>}
        <span className="ml-auto text-xs text-navy-400">{data.applied_today} of {data.effective.daily_cap} used today · last run {data.last_run_at ? fmtDate(data.last_run_at, true) : "never"}</span>
      </div>

      <div className="space-y-3">
        <Check label={<>The candidate consents to Job Agent <b>sending applications automatically</b> on their behalf
          {data.consent_recorded_at && <span className="text-navy-400"> (recorded {fmtDate(data.consent_recorded_at, true)})</span>}</>}
          checked={!!form.consent_auto_apply} onChange={(v) => setForm({ ...form, consent_auto_apply: v, enabled: v ? form.enabled : false })} />
        <Check label="Turn on Job Agent for this candidate" checked={!!form.enabled} disabled={!form.consent_auto_apply}
          onChange={(v) => setForm({ ...form, enabled: v })} />

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Job titles to search for" hint="Comma-separated. Empty = the candidate's preferred titles.">
            <Input value={form.keywords} onChange={set("keywords")} placeholder="e.g. Data Analyst, BI Analyst" />
          </Field>
          <Field label="Locations" hint="Comma-separated. Empty = the candidate's preferred locations.">
            <Input value={form.locations} onChange={set("locations")} placeholder="e.g. Leeds, Remote" />
          </Field>
          <Field label="Applications per day" hint={`Empty = agency default (${data.effective.daily_cap})`}>
            <Input type="number" min={0} max={50} value={form.daily_cap} onChange={set("daily_cap")} />
          </Field>
          <Field label="Minimum match score (%)" hint={`Empty = agency default (${data.effective.min_score}%)`}>
            <Input type="number" min={0} max={100} value={form.min_score} onChange={set("min_score")} />
          </Field>
        </div>
        <div className="text-xs text-navy-500">
          Searches: {data.effective.searches.length
            ? data.effective.searches.map((s: any) => `"${s.keywords}"${s.location ? ` in ${s.location}` : ""}`).join(", ")
            : "none: add job titles above or to the candidate's preferred titles"}
        </div>
      </div>
    </Card>
  );
}

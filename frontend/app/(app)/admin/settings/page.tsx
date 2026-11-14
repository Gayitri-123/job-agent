"use client";
import { useEffect, useState } from "react";
import { Bot, Database, Rss, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { Check } from "@/components/CandidateForm";
import { Badge, Button, Card, Field, Input, PageHeader, Select, Spinner, toast, useLoad } from "@/components/ui";

export default function SettingsPage() {
  const { data, setData } = useLoad(() => api.get("/settings"), []);
  const { data: integ, reload: reloadInteg } = useLoad(() => api.get("/integrations"), []);
  const { data: templates } = useLoad(() => api.get("/templates"), []);
  const [s, setS] = useState<any>(null);
  useEffect(() => { if (data) setS(data); }, [data]);
  if (!s || !integ) return <Spinner />;

  async function save() {
    const { _runtime, ...values } = s;
    try {
      const r = await api.put("/settings", { values: { ...values, daily_target: Number(values.daily_target), retention_days: Number(values.retention_days), automation_rate_per_minute: Number(values.automation_rate_per_minute), monthly_ai_budget_usd: Number(values.monthly_ai_budget_usd) } });
      setData(r);
      reloadInteg();
      toast("Settings saved");
    } catch (e: any) { toast(e.message, "err"); }
  }
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setS({ ...s, [k]: e.target.value });

  return (
    <>
      <PageHeader title="Settings" subtitle="Platform-wide configuration. Changes are audited." actions={<Button onClick={save}>Save settings</Button>} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Agency & productivity">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Agency name"><Input value={s.agency_name} onChange={set("agency_name")} /></Field>
            <Field label="Default daily target" hint="Confirmed applications per executive per day"><Input type="number" min={1} value={s.daily_target} onChange={set("daily_target")} /></Field>
            <Field label="Default CV template">
              <Select value={s.default_template} onChange={set("default_template")}>{(templates as any[] | null)?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>
            </Field>
            <Field label="Monthly AI budget (USD)" hint="Hard cap: once recorded AI cost this month reaches it, AI calls stop and the built-in engine is used. 0 = no cap."><Input type="number" min={0} value={s.monthly_ai_budget_usd} onChange={set("monthly_ai_budget_usd")} /></Field>
          </div>
        </Card>

        <Card title={<span className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-teal-600" />Compliance</span>}>
          <div className="space-y-3">
            <Check label="Require human review (checklist) before any submission" checked={!!s.require_human_review} onChange={(v) => setS({ ...s, require_human_review: v })} />
            <Field label="Data retention (days)" hint="Candidates not updated within this period are flagged on the Agency overview for review or erasure"><Input type="number" min={30} value={s.retention_days} onChange={set("retention_days")} /></Field>
            <p className="text-xs text-navy-500">Sensitive fields (phone, work authorisation) are encrypted at rest. Candidates can request erasure from the portal; Super Admins action it from the candidate profile.</p>
          </div>
        </Card>

        <Card title={<span className="flex items-center gap-2"><Bot className="h-4 w-4 text-navy-500" />Controlled automation</span>}>
          <div className="space-y-3">
            <Check label="Enable automated submission for approved channels" checked={!!s.automation_enabled} onChange={(v) => setS({ ...s, automation_enabled: v })} />
            <Field label="Rate limit (submissions per minute, per executive, per channel)"><Input type="number" min={1} max={30} value={s.automation_rate_per_minute} onChange={set("automation_rate_per_minute")} /></Field>
            <div>
              <div className="mb-1 text-xs font-semibold text-navy-700">Approved application channels</div>
              <ul className="space-y-1 text-sm">
                {integ.application_channels.map((c: any) => <li key={c.id} className="flex items-center justify-between"><span>{c.name}</span><span className="text-xs text-navy-400">{c.hosts.join(", ")}</span></li>)}
              </ul>
            </div>
            <p className="rounded-lg bg-navy-50 p-3 text-xs text-navy-600">{integ.policy}</p>
          </div>
        </Card>

        <Card title={<span className="flex items-center gap-2"><Rss className="h-4 w-4 text-navy-500" />Job feeds & runtime</span>}>
          <ul className="space-y-1.5 text-sm">
            {integ.job_feeds.map((f: any) => <li key={f.id} className="flex items-center justify-between"><span>{f.name}</span><Badge tone={f.configured ? "teal" : "slate"}>{f.configured ? "Configured" : "Not configured"}</Badge></li>)}
          </ul>
          <div className="mt-4 space-y-1.5 border-t border-navy-100 pt-4 text-sm">
            <div className="flex justify-between"><span className="flex items-center gap-1.5"><Bot className="h-3.5 w-3.5" />AI engine</span><span className="font-medium">{s._runtime.ai_engine}</span></div>
            <div className="flex justify-between"><span>AI provider key</span><Badge tone={s._runtime.openai_configured ? "teal" : "amber"}>{s._runtime.openai_configured ? "Configured" : "Not set — local engine"}</Badge></div>
            <div className="flex justify-between"><span className="flex items-center gap-1.5"><Database className="h-3.5 w-3.5" />Database</span><span className="font-medium">{s._runtime.database}</span></div>
            <div className="flex justify-between"><span>Background worker</span><span className="font-medium">{s._runtime.worker_in_process ? "In-process" : "External"}</span></div>
          </div>
          <p className="mt-3 text-xs text-navy-400">API keys are set as server environment variables (OPENAI_API_KEY, REED_API_KEY, ADZUNA_APP_ID/KEY), never in the browser.</p>
        </Card>
      </div>
    </>
  );
}

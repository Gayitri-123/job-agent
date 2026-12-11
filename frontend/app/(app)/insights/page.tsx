"use client";
import { useState } from "react";
import Link from "next/link";
import { Send } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, PageHeader, Spinner, Stat, Table, Td, Textarea, Th, toast, useLoad } from "@/components/ui";

function RateTable({ rows, label }: { rows: any[]; label: string }) {
  if (!rows?.length) return <Empty title="No submitted applications yet" />;
  return (
    <Table head={<><Th>{label}</Th><Th>Applications</Th><Th>Advanced</Th><Th>Advance rate</Th></>}>
      {rows.map((r) => (
        <tr key={r.key}><Td>{r.key}</Td><Td>{r.applications}</Td><Td>{r.advanced}</Td><Td>{r.advance_rate}%</Td></tr>
      ))}
    </Table>
  );
}

export default function InsightsPage() {
  const { user } = useAuth();
  const isMgr = user?.role === "super_admin" || user?.role === "manager";
  const fu = useLoad(() => api.get("/insights/follow-ups"), []);
  const fn = useLoad(() => (isMgr ? api.get("/insights/funnel") : Promise.resolve(null)), [isMgr]);
  const pt = useLoad(() => (isMgr ? api.get("/insights/patterns") : Promise.resolve(null)), [isMgr]);
  const [sendRow, setSendRow] = useState<any>(null);
  const [toEmail, setToEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [msgBody, setMsgBody] = useState("");
  const [sending, setSending] = useState(false);

  async function sendFollowup(e: React.FormEvent) {
    e.preventDefault();
    if (!sendRow) return;
    setSending(true);
    try {
      const r = await api.post(`/insights/applications/${sendRow.application_id}/send-followup`, { to_email: toEmail, subject, body: msgBody });
      toast(r.mode === "outbox" ? "Follow-up saved to Outbox (test mode)" : "Follow-up sent");
      setSendRow(null);
    } catch (err: any) { toast(err.message, "err"); } finally { setSending(false); }
  }
  if (fu.error) return <ErrorBox error={fu.error} />;
  if (!fu.data) return <Spinner />;
  const f = fn.data, p = pt.data;
  return (
    <div className="space-y-6">
      <PageHeader title="Insights" subtitle="Follow-ups, funnel and patterns from submitted applications" />
      {f && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Submitted" value={f.submitted} />
          <Stat label="Interview rate" value={`${f.interview_rate}%`} accent />
          <Stat label="Offer rate" value={`${f.offer_rate}%`} />
          <Stat label="Rejection rate" value={`${f.rejection_rate}%`} />
        </div>
      )}
      <Card title={`Follow-ups due (${fu.data.length})`}>
        {fu.data.length === 0 ? <Empty title="Nothing to chase today" /> : (
          <Table head={<><Th>Candidate</Th><Th>Job</Th><Th>Days</Th><Th>Stage</Th><Th>Draft</Th><Th /></>}>
            {fu.data.map((r: any) => (
              <tr key={r.application_id}>
                <Td><Link href={`/applications/${r.application_id}`} className="font-medium text-navy-900 hover:text-teal-600">{r.candidate}</Link></Td>
                <Td>{r.job_title} · {r.company}</Td><Td>{r.days_since_applied}</Td>
                <Td><Badge tone={r.overdue ? "red" : "amber"}>{r.overdue ? "Overdue" : `Follow-up ${r.stage}`}</Badge></Td>
                <Td className="max-w-md text-xs text-navy-500">{r.draft}</Td>
                <Td className="text-right">
                  <Button size="sm" variant="secondary" onClick={() => {
                    setSendRow(r); setToEmail("");
                    setSubject(`Follow-up: ${r.candidate} — ${r.job_title}`);
                    setMsgBody(r.draft || "");
                  }}><Send className="h-3.5 w-3.5" />Send</Button>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Modal open={!!sendRow} onClose={() => setSendRow(null)} title={sendRow ? `Send follow-up (${sendRow.company})` : ""}>
        <form onSubmit={sendFollowup} className="space-y-3">
          <Field label="Employer / recruiter email"><Input type="email" required value={toEmail} onChange={(e) => setToEmail(e.target.value)} placeholder="hiring@employer.co.uk" /></Field>
          <Field label="Subject"><Input required value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
          <Field label="Message"><Textarea rows={5} required value={msgBody} onChange={(e) => setMsgBody(e.target.value)} /></Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setSendRow(null)}>Cancel</Button>
            <Button type="submit" variant="teal" loading={sending}>Send follow-up</Button>
          </div>
        </form>
      </Modal>
      {p && (
        <>
          <Card title="Advance rate by channel"><RateTable rows={p.by_channel} label="Channel" /></Card>
          <Card title="Advance rate by match-score band"><RateTable rows={p.by_score_band} label="Score band" /></Card>
          <Card title="Score calibration">
            <p className="text-sm text-navy-700">{p.calibration.verdict}</p>
            <p className="mt-1 text-xs text-navy-500">
              Advanced avg {p.calibration.advanced_avg_score ?? "–"} · not advanced avg {p.calibration.not_advanced_avg_score ?? "–"}
            </p>
          </Card>
          <Card title="Top failure reasons">
            {p.top_failure_reasons.length === 0 ? <Empty title="None recorded" /> :
              <ul className="space-y-1 text-sm">{p.top_failure_reasons.map((r: any) => <li key={r.reason}>{r.count}× {r.reason}</li>)}</ul>}
          </Card>
        </>
      )}
    </div>
  );
}

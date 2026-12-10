"use client";
import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { Bot, CheckCircle2, ExternalLink, Hand, Inbox, Mail, Play, Plus, RefreshCw, Send, Users, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, ROUTE_LABEL, sourceLabel, timeAgo } from "@/lib/format";
import { AddJobModal } from "@/components/AddJobModal";
import { Badge, Button, Card, cx, Empty, ErrorBox, Input, Modal, PageHeader, ScoreBadge, Spinner, Stat, StatusBadge, Table, Td, Th, toast, useLoad } from "@/components/ui";

const TABS = [
  { id: "awaiting_approval", label: "Awaiting approval" },
  { id: "needs_human", label: "Apply by hand" },
  { id: "applied", label: "Applied" },
  { id: "test_sent", label: "Sent in test mode" },
  { id: "skipped,rejected,failed", label: "Skipped & rejected" },
  { id: "runs", label: "Runs" },
  { id: "outbox", label: "Outbox" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export default function AgentPage() {
  const { user } = useAuth();
  const { data: ov, error, reload } = useLoad(() => api.get("/agent/overview"), []);
  const [tab, setTab] = useState<TabId>("awaiting_approval");
  const [tick, setTick] = useState(0);
  const [starting, setStarting] = useState(false);
  const [adding, setAdding] = useState(false);

  // While a run is in progress, refresh every 3 seconds.
  useEffect(() => {
    if (!ov?.running) return;
    const h = setInterval(() => { reload(); setTick((t) => t + 1); }, 3000);
    return () => clearInterval(h);
  }, [ov?.running, reload]);

  if (error) return <ErrorBox error={error} />;
  if (!ov) return <Spinner />;
  const refresh = () => { reload(); setTick((t) => t + 1); };

  async function runAll() {
    setStarting(true);
    try {
      await api.post("/agent/run", {});
      toast("Job Agent started. This page updates as it works.");
      setTimeout(refresh, 800);
    } catch (e: any) { toast(e.message, "err"); } finally { setStarting(false); }
  }

  const today = ov.today || {};
  const open = ov.open || {};
  const isAdmin = user?.role === "super_admin";

  return (
    <>
      <PageHeader title="Job Agent"
        subtitle={<>Finds jobs for enrolled candidates every day at {String(ov.run_hour).padStart(2, "0")}:00 UK time, writes tailored CVs and cover letters, and sends applications where the employer allows it.</>}
        actions={<>
          <Button variant="secondary" onClick={refresh}><RefreshCw className="h-4 w-4" />Refresh</Button>
          <Button variant="secondary" onClick={() => setAdding(true)}><Plus className="h-4 w-4" />Add a job</Button>
          <Button variant="teal" onClick={runAll} loading={starting || ov.running} disabled={!ov.enabled}>
            <Play className="h-4 w-4" />{ov.running ? "Running…" : user?.role === "executive" ? "Run for my candidates" : "Run now"}
          </Button>
        </>} />

      {!ov.enabled && (
        <Banner tone="amber">
          Job Agent is switched off, so it won&apos;t run on schedule or on demand.{" "}
          {isAdmin ? <Link className="font-medium underline" href="/admin/settings">Turn it on in Settings</Link> : "Ask a Super Admin to turn it on in Settings."}
        </Banner>
      )}
      {ov.mail.mode !== "smtp" && (
        <Banner tone="blue"><Mail className="h-4 w-4 shrink-0" /><span><b>Test mode.</b> {ov.mail.description} Applications sent by email in test mode are not counted as applied.</span></Banner>
      )}
      {ov.mail.problem && <Banner tone="red">Email problem: {ov.mail.problem}</Banner>}
      {ov.sources.some((s: any) => !s.configured) && (
        <Banner tone="amber">Some job feeds aren&apos;t configured and will be skipped: {ov.sources.filter((s: any) => !s.configured).map((s: any) => s.name).join(", ")}.</Banner>
      )}

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Applied today" value={today.applied || 0} icon={<CheckCircle2 className="h-4 w-4" />} accent />
        <Stat label="Awaiting approval" value={open.awaiting_approval || 0} icon={<Send className="h-4 w-4" />} />
        <Stat label="Apply by hand" value={open.needs_human || 0} icon={<Hand className="h-4 w-4" />} />
        <Stat label="Test sends today" value={today.test_sent || 0} icon={<Inbox className="h-4 w-4" />} />
        <Stat label="Candidates enrolled" value={ov.enrolled_candidates} icon={<Users className="h-4 w-4" />} hint="Turn on per candidate, Job Agent tab" />
        <Stat label="Agency cap today" value={`${ov.caps.agency_used_today}/${ov.caps.agency}`} icon={<Bot className="h-4 w-4" />}
          hint={`${ov.mode === "auto" ? "Auto-send" : "Approval"} mode · ${ov.min_score}% min match`} />
      </div>

      {ov.last_run && (
        <p className="mb-3 text-xs text-navy-500">
          Last run {timeAgo(ov.last_run.started_at)} ({ov.last_run.trigger}) · {ov.last_run.status === "running" ? "in progress" : ov.last_run.status}
          {" · "}{ov.last_run.stats.candidates} candidates, {ov.last_run.stats.jobs_found} jobs found
        </p>
      )}

      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-navy-100">
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)}
            className={cx("-mb-px whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium", tab === t.id ? "border-teal-500 text-navy-900" : "border-transparent text-navy-500 hover:text-navy-800")}>
            {t.label}
            {t.id === "awaiting_approval" && open.awaiting_approval ? <span className="ml-1.5 rounded-full bg-amber-100 px-1.5 text-xs text-amber-800">{open.awaiting_approval}</span> : null}
            {t.id === "needs_human" && open.needs_human ? <span className="ml-1.5 rounded-full bg-violet-100 px-1.5 text-xs text-violet-800">{open.needs_human}</span> : null}
          </button>
        ))}
      </div>

      <AddJobModal open={adding} onClose={() => setAdding(false)} onDone={() => { setTab("needs_human"); refresh(); }} />

      {tab === "runs" ? <Runs key={tick} /> : tab === "outbox" ? <Outbox key={tick} /> : <Tasks key={`${tab}-${tick}`} status={tab} onChange={refresh} />}
    </>
  );
}

function Banner({ tone, children }: { tone: "amber" | "blue" | "red"; children: React.ReactNode }) {
  const c = { amber: "border-amber-200 bg-amber-50 text-amber-900", blue: "border-blue-200 bg-blue-50 text-blue-900", red: "border-red-200 bg-red-50 text-red-800" }[tone];
  return <div className={cx("mb-3 flex items-center gap-2 rounded-lg border px-4 py-3 text-sm", c)}>{children}</div>;
}

function Tasks({ status, onChange }: { status: string; onChange: () => void }) {
  const { data, error, reload } = useLoad(() => api.get(`/agent/tasks?status=${status}`), [status]);
  const [busy, setBusy] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState<any>(null);
  const [reason, setReason] = useState("");

  async function approve(t: any) {
    setBusy(t.id);
    try {
      const r = await api.post(`/agent/tasks/${t.id}/approve`);
      toast(r.status === "applied" ? `Sent: ${t.job_title} at ${t.company}` : r.reason || r.status, r.status === "failed" ? "err" : "ok");
      reload(); onChange();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(null); }
  }
  async function reject() {
    try {
      await api.post(`/agent/tasks/${rejecting.id}/reject`, { reason });
      toast("Rejected. Nothing was sent.");
      setRejecting(null); setReason(""); reload(); onChange();
    } catch (e: any) { toast(e.message, "err"); }
  }

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  if (!data.length) return <Card><Empty title="Nothing here">{EMPTY[status] || "No items yet."}</Empty></Card>;

  return (
    <Card pad={false}>
      <Table head={<><Th>Candidate</Th><Th>Job</Th><Th>Match</Th><Th>Route</Th><Th>Status</Th><Th className="text-right">Actions</Th></>}>
        {data.map((t: any) => (
          <tr key={t.id} className="align-top">
            <Td><Link href={`/candidates/${t.candidate_id}`} className="font-medium text-navy-900 hover:underline">{t.candidate_name}</Link>
              <div className="text-xs text-navy-400">{timeAgo(t.created_at)}</div></Td>
            <Td>
              <div className="font-medium">{t.job_title}</div>
              <div className="text-xs text-navy-500">{t.company}{t.location ? ` · ${t.location}` : ""}{t.salary ? ` · ${t.salary}` : ""}</div>
              <div className="flex items-center gap-2">
                {t.source && <span className="text-[11px] font-medium uppercase tracking-wide text-navy-400">{sourceLabel(t.source)}</span>}
                {t.job_url && <a href={t.job_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-teal-700 hover:underline">Advert<ExternalLink className="h-3 w-3" /></a>}
              </div>
            </Td>
            <Td><ScoreBadge score={t.score} /></Td>
            <Td><div className="text-sm">{ROUTE_LABEL[t.route] || t.route}</div>{t.route_target && <div className="max-w-[180px] truncate text-xs text-navy-400" title={t.route_target}>{t.route_target}</div>}</Td>
            <Td className="max-w-sm"><StatusBadge kind="agent" status={t.status} />{t.reason && <div className="mt-1 text-xs text-navy-500">{t.reason}</div>}</Td>
            <Td className="text-right">
              <div className="flex flex-wrap justify-end gap-1.5">
                {t.application_id && <Link href={`/applications/${t.application_id}`}><Button size="sm" variant="secondary">{t.status === "needs_human" ? "Open & apply" : "Review"}</Button></Link>}
                {(t.status === "awaiting_approval" || t.status === "failed") && t.route !== "human" && (
                  <Button size="sm" variant="teal" loading={busy === t.id} onClick={() => approve(t)}><Send className="h-3.5 w-3.5" />Approve & send</Button>)}
                {["awaiting_approval", "needs_human", "failed"].includes(t.status) && (
                  <Button size="sm" variant="ghost" onClick={() => setRejecting(t)}><XCircle className="h-3.5 w-3.5" />Reject</Button>)}
              </div>
            </Td>
          </tr>
        ))}
      </Table>
      <Modal open={!!rejecting} onClose={() => setRejecting(null)} title="Reject this application?">
        {rejecting && <p className="mb-3 text-sm text-navy-600">{rejecting.candidate_name} → {rejecting.job_title} at {rejecting.company}. Nothing will be sent, and the agent won&apos;t suggest this job again.</p>}
        <Input placeholder="Reason (optional)" value={reason} onChange={(e) => setReason(e.target.value)} />
        <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setRejecting(null)}>Cancel</Button><Button variant="danger" onClick={reject}>Reject</Button></div>
      </Modal>
    </Card>
  );
}

const EMPTY: Record<string, string> = {
  awaiting_approval: "Applications the agent has prepared wait here for approval before they're sent.",
  needs_human: "Jobs on sites the agent can't submit to (job boards, sites with logins or CAPTCHAs) appear here, with the CV and cover letter ready.",
  applied: "Confirmed applications appear here.",
  test_sent: "In test mode, emailed applications are kept in the outbox and listed here.",
};

function Runs() {
  const { data, error } = useLoad(() => api.get("/agent/runs"), []);
  const [open, setOpen] = useState<number | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  if (!data.length) return <Card><Empty title="No runs yet">Use Run now, or wait for the daily run.</Empty></Card>;
  return (
    <Card pad={false}>
      <Table head={<><Th>Started</Th><Th>Trigger</Th><Th>Status</Th><Th>Candidates</Th><Th>Jobs found</Th><Th>Outcome</Th><Th></Th></>}>
        {data.map((r: any) => (
          <Fragment key={r.id}>
            <tr>
              <Td>{fmtDate(r.started_at, true)}</Td>
              <Td className="capitalize">{r.trigger}</Td>
              <Td><Badge tone={r.status === "done" ? "teal" : r.status === "failed" ? "red" : "blue"} dot>{r.status}</Badge></Td>
              <Td>{r.stats.candidates}</Td>
              <Td>{r.stats.jobs_found}</Td>
              <Td className="text-xs text-navy-600">
                {["applied", "test_sent", "awaiting_approval", "needs_human", "failed"].filter((k) => r.stats[k]).map((k) => `${r.stats[k]} ${k.replace("_", " ")}`).join(", ") || "—"}
                {r.stats.skipped ? `, ${r.stats.skipped} skipped` : ""}
              </Td>
              <Td>{r.log?.length > 0 && <Button size="sm" variant="ghost" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide" : "Notes"} ({r.log.length})</Button>}</Td>
            </tr>
            {open === r.id && (
              <tr><Td colSpan={7}><ul className="list-disc space-y-0.5 pl-5 text-xs text-navy-600">{r.log.map((l: string, i: number) => <li key={i}>{l}</li>)}</ul>{r.error && <p className="mt-1 text-xs text-red-700">{r.error}</p>}</Td></tr>
            )}
          </Fragment>
        ))}
      </Table>
    </Card>
  );
}

function Outbox() {
  const { data, error } = useLoad(() => api.get("/agent/outbox"), []);
  const [view, setView] = useState<any>(null);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  if (!data.length) return <Card><Empty title="No emails yet">Applications and daily summaries the agent emails appear here.</Empty></Card>;
  return (
    <Card pad={false}>
      <Table head={<><Th>When</Th><Th>Type</Th><Th>To</Th><Th>Subject</Th><Th>Status</Th></>}>
        {data.map((e: any) => (
          <tr key={e.id} className="cursor-pointer hover:bg-navy-50/50" onClick={async () => setView(await api.get(`/agent/outbox/${e.id}`))}>
            <Td>{fmtDate(e.created_at, true)}</Td>
            <Td className="capitalize">{e.kind}</Td>
            <Td><div className="max-w-[220px] truncate">{e.to}</div>{e.intended_to && <div className="text-xs text-navy-400">meant for {e.intended_to}</div>}</Td>
            <Td><div className="max-w-md truncate">{e.subject}</div>{e.attachments?.length > 0 && <div className="text-xs text-navy-400">{e.attachments.length} attachment(s)</div>}</Td>
            <Td><Badge tone={e.status === "sent" ? "teal" : e.status === "failed" ? "red" : "blue"} dot>{e.status === "outbox" ? "Not sent (test)" : e.status}</Badge></Td>
          </tr>
        ))}
      </Table>
      <Modal open={!!view} onClose={() => setView(null)} title={view?.subject || ""} wide>
        {view && (
          <div className="space-y-3 text-sm">
            <div className="text-navy-500">To <b className="text-navy-800">{view.to}</b>{view.intended_to && <> (meant for {view.intended_to})</>} · {fmtDate(view.created_at, true)}</div>
            {view.attachments?.length > 0 && <div className="flex flex-wrap gap-2">{view.attachments.map((a: any) => <Badge key={a.name}>{a.name} · {Math.round(a.size / 1024)} KB</Badge>)}</div>}
            {view.error && <ErrorBox error={view.error} />}
            <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-lg bg-navy-50 p-4 font-sans text-navy-800">{view.body}</pre>
          </div>
        )}
      </Modal>
    </Card>
  );
}

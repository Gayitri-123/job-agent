"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { AlertTriangle, CheckCircle2, ClipboardCheck, FileText, Layers, Mail, Users } from "lucide-react";
import { api } from "@/lib/api";
import { isManager, useAuth } from "@/lib/auth";
import { APP_STATUS, timeAgo } from "@/lib/format";
import { BarChart, HBars, SERIES, TargetProgress } from "@/components/charts";
import { ApplicationsTable } from "@/components/ApplicationsTable";
import { Button, Card, ErrorBox, PageHeader, Spinner, Stat, useLoad } from "@/components/ui";

function Dashboard() {
  const { user } = useAuth();
  const sp = useSearchParams();
  const execId = isManager(user) ? sp.get("executive_id") : null;
  const { data: d, error } = useLoad(() => api.get(`/dashboard/executive${execId ? `?executive_id=${execId}` : ""}`), [execId]);

  if (error) return <ErrorBox error={error} />;
  if (!d) return <Spinner />;
  const t = d.today;
  const statusRows = Object.entries(d.status_breakdown as Record<string, number>)
    .map(([k, v]) => ({ label: APP_STATUS[k]?.label ?? k, value: v })).sort((a, b) => b.value - a.value);

  return (
    <>
      <PageHeader
        title={execId ? `${d.executive.full_name}'s dashboard` : `Good ${new Date().getHours() < 12 ? "morning" : "afternoon"}, ${d.executive.full_name.split(" ")[0]}`}
        subtitle={new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}
        actions={!execId && <>
          <Link href="/bulk"><Button variant="secondary"><Layers className="h-4 w-4" />Bulk processing</Button></Link>
          <Link href="/builder"><Button variant="teal"><FileText className="h-4 w-4" />New tailored CV</Button></Link>
        </>}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Today's target" className="lg:col-span-1"><TargetProgress done={t.submitted} target={t.target} /></Card>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:col-span-2">
          <Stat label="Assigned candidates" value={t.assigned_candidates} icon={<Users className="h-4 w-4" />} />
          <Stat label="Jobs processed" value={t.jobs_processed} hint="today" icon={<ClipboardCheck className="h-4 w-4" />} />
          <Stat label="Resumes generated" value={t.resumes_generated} hint="today" icon={<FileText className="h-4 w-4" />} />
          <Stat label="Cover letters" value={t.cover_letters_generated} hint="today" icon={<Mail className="h-4 w-4" />} />
          <Stat label="Submitted" value={t.submitted} hint="with evidence, today" accent icon={<CheckCircle2 className="h-4 w-4" />} />
          <Stat label="Pending review" value={t.pending_review} hint={`${t.failed} failed today · ${d.queue_depth} in AI queue`} icon={<AlertTriangle className="h-4 w-4" />} />
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title={`This week · ${d.week_total_submitted} submitted`} className="lg:col-span-2">
          <BarChart data={d.week} series={[
            { key: "prepared", label: "Prepared", color: SERIES.prepared },
            { key: "submitted", label: "Submitted", color: SERIES.submitted },
          ]} />
        </Card>
        <Card title="Pipeline by status"><HBars rows={statusRows} /></Card>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <ApplicationsTable title="My work" pageSize={10} initial={execId ? { executive_id: execId } : {}} />
        </div>
        <Card title="Recent activity" pad={false}>
          <ul className="max-h-[560px] divide-y divide-navy-50 overflow-y-auto">
            {d.recent_activity.map((a: any) => (
              <li key={a.id} className="px-5 py-3">
                <div className="text-sm text-navy-800">{a.summary || a.action}</div>
                <div className="mt-0.5 text-xs text-navy-400">{a.action.replace(/[._]/g, " ")} · {timeAgo(a.created_at)}</div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}

export default function Page() {
  return <Suspense fallback={<Spinner />}><Dashboard /></Suspense>;
}

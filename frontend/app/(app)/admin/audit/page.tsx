"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { Button, Card, Input, PageHeader, Select, Spinner, Table, Td, Th, useLoad } from "@/components/ui";

const ENTITIES = ["", "application", "candidate", "resume_version", "cover_letter", "bulk_batch", "user", "job"];

export default function Audit() {
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(0);
  const size = 50;
  const { data, loading } = useLoad(() => api.get(`/audit?limit=${size}&offset=${page * size}${entity ? `&entity_type=${entity}` : ""}${action ? `&action=${encodeURIComponent(action)}` : ""}`), [entity, action, page]);

  return (
    <>
      <PageHeader title="Audit log" subtitle="Every login, document generation, download, status change, submission and erasure is recorded." />
      <Card pad={false}>
        <div className="grid gap-2 border-b border-navy-100 p-4 sm:grid-cols-3">
          <Select value={entity} onChange={(e) => { setEntity(e.target.value); setPage(0); }}>
            {ENTITIES.map((x) => <option key={x} value={x}>{x ? x.replace(/_/g, " ") : "All entities"}</option>)}
          </Select>
          <Input placeholder="Action prefix, e.g. application.submitted" value={action} onChange={(e) => { setAction(e.target.value); setPage(0); }} />
        </div>
        {loading && !data ? <Spinner /> : (
          <Table head={<><Th>When</Th><Th>User</Th><Th>Action</Th><Th>Entity</Th><Th>Summary</Th></>}>
            {data?.items.map((a: any) => (
              <tr key={a.id}>
                <Td className="whitespace-nowrap text-xs text-navy-500">{fmtDate(a.created_at, true)}</Td>
                <Td className="whitespace-nowrap">{a.user_name}</Td>
                <Td><code className="rounded bg-navy-50 px-1.5 py-0.5 text-xs">{a.action}</code></Td>
                <Td className="whitespace-nowrap text-xs text-navy-500">{a.entity_type ? `${a.entity_type} #${a.entity_id ?? "—"}` : "—"}</Td>
                <Td className="text-navy-700">{a.summary}</Td>
              </tr>
            ))}
          </Table>
        )}
        {data && (
          <div className="flex items-center justify-between border-t border-navy-100 px-4 py-3 text-sm text-navy-500">
            <span>{data.total} entries</span>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button size="sm" variant="secondary" disabled={(page + 1) * size >= data.total} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}

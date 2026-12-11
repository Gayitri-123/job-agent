"use client";
import { useState } from "react";
import { UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import { ROLE_LABEL, Role, useAuth } from "@/lib/auth";
import { timeAgo } from "@/lib/format";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner, Table, Td, Th, toast, useLoad } from "@/components/ui";

export default function Team() {
  const { user } = useAuth();
  const isSuper = user?.role === "super_admin";
  const { data: users, reload } = useLoad(() => api.get("/users"), []);
  const { data: settings } = useLoad(() => api.get("/settings"), []);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ full_name: "", email: "", role: "candidate", password: "", daily_target: "" });
  const [err, setErr] = useState<string | null>(null);

  const canEdit = (u: any) => isSuper || (user?.role === "manager" && u.role === "executive");

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setErr(null);
    try {
      await api.post("/users", { ...form, daily_target: form.daily_target ? Number(form.daily_target) : null });
      toast("User created");
      setOpen(false);
      setForm({ full_name: "", email: "", role: "candidate", password: "", daily_target: "" });
      reload();
    } catch (e: any) { setErr(e.message); }
  }
  async function update(id: number, body: any) {
    try { await api.patch(`/users/${id}`, body); toast("Updated"); reload(); } catch (e: any) { toast(e.message, "err"); }
  }

  if (!users) return <Spinner />;
  const staff = (users as any[]).filter((u) => u.role !== "candidate");
  const portal = (users as any[]).filter((u) => u.role === "candidate");

  return (
    <>
      <PageHeader title="Team & assignment" subtitle={`Default daily target: ${settings?.daily_target ?? 100} confirmed applications per executive. Set a per-person override below. Assign candidates from the Candidates page.`}
        actions={<Button variant="teal" onClick={() => setOpen(true)}><UserPlus className="h-4 w-4" />Add user</Button>} />
      <Card title="Agency staff" pad={false}>
        <Table head={<><Th>Name</Th><Th>Email</Th><Th>Role</Th><Th>Daily target</Th><Th>Status</Th><Th>Last login</Th></>}>
          {staff.map((u) => (
            <tr key={u.id}>
              <Td className="font-medium">{u.full_name}</Td>
              <Td className="text-navy-600">{u.email}</Td>
              <Td>
                {isSuper && u.id !== user?.id ? (
                  <Select value={u.role} onChange={(e) => update(u.id, { role: e.target.value })} className="w-44">
                    {(["super_admin", "manager", "executive"] as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </Select>
                ) : <Badge tone="navy">{ROLE_LABEL[u.role as Role]}</Badge>}
              </Td>
              <Td>
                {u.role === "executive" && canEdit(u) ? (
                  <Input type="number" min={1} className="w-24" defaultValue={u.daily_target ?? ""} placeholder={String(settings?.daily_target ?? 100)}
                    onBlur={(e) => { const v = e.target.value ? Number(e.target.value) : null; if (v !== u.daily_target) update(u.id, { daily_target: v }); }} />
                ) : <span className="text-navy-400">—</span>}
              </Td>
              <Td>
                {canEdit(u) && u.id !== user?.id ? (
                  <button onClick={() => update(u.id, { is_active: !u.is_active })}><Badge tone={u.is_active ? "teal" : "slate"}>{u.is_active ? "Active" : "Disabled"}</Badge></button>
                ) : <Badge tone={u.is_active ? "teal" : "slate"}>{u.is_active ? "Active" : "Disabled"}</Badge>}
              </Td>
              <Td className="text-xs text-navy-500">{timeAgo(u.last_login_at)}</Td>
            </tr>
          ))}
        </Table>
      </Card>

      <Card title="Candidate portal accounts" className="mt-4" pad={false}>
        {!portal.length ? <Empty title="No candidate portal accounts yet" /> : (
          <Table head={<><Th>Name</Th><Th>Email</Th><Th>Status</Th><Th>Last login</Th></>}>
            {portal.map((u) => (
              <tr key={u.id}><Td className="font-medium">{u.full_name}</Td><Td className="text-navy-600">{u.email}</Td><Td><Badge tone={u.is_active ? "teal" : "slate"}>{u.is_active ? "Active" : "Disabled"}</Badge></Td><Td className="text-xs text-navy-500">{timeAgo(u.last_login_at)}</Td></tr>
            ))}
          </Table>
        )}
      </Card>

      <Modal open={open} onClose={() => setOpen(false)} title="Add user">
        <form onSubmit={create} className="space-y-3">
          <Field label="Full name"><Input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
          <Field label="Email"><Input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
          <Field label="Role">
            <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="candidate">Candidate (portal login)</option>
              <option value="executive">Executive</option>
              {isSuper && <><option value="manager">Agency Manager</option><option value="super_admin">Super Admin</option></>}
            </Select>
          </Field>
          <Field label="Temporary password" hint="At least 8 characters"><Input required type="password" minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
          {form.role === "executive" && <Field label="Daily target override (optional)"><Input type="number" min={1} value={form.daily_target} onChange={(e) => setForm({ ...form, daily_target: e.target.value })} /></Field>}
          <ErrorBox error={err} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit">Create</Button></div>
        </form>
      </Modal>
    </>
  );
}

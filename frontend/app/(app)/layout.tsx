"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BarChart3, Bell, Bot, LineChart, Briefcase, ClipboardList, FileText, KeyRound, Layers, LayoutDashboard, LogOut, Menu, Plane, ScrollText, Settings, Users, UsersRound,
} from "lucide-react";
import { api } from "@/lib/api";
import { ROLE_LABEL, Role, useAuth } from "@/lib/auth";
import { Button, cx, ErrorBox, Field, Input, Modal, Spinner, toast } from "@/components/ui";

type NavItem = { href: string; label: string; icon: React.ElementType; roles: Role[] };
const STAFF: Role[] = ["super_admin", "manager", "executive"];
const MGR: Role[] = ["super_admin", "manager"];

const NAV: NavItem[] = [
  { href: "/admin", label: "Agency overview", icon: BarChart3, roles: MGR },
  { href: "/dashboard", label: "My dashboard", icon: LayoutDashboard, roles: ["executive"] },
  { href: "/agent", label: "Job Agent", icon: Bot, roles: STAFF },
  { href: "/candidates", label: "Candidates", icon: Users, roles: STAFF },
  { href: "/builder", label: "AI Resume Builder", icon: FileText, roles: STAFF },
  { href: "/bulk", label: "Bulk processing", icon: Layers, roles: STAFF },
  { href: "/applications", label: "Applications", icon: ClipboardList, roles: STAFF },
  { href: "/insights", label: "Insights", icon: LineChart, roles: STAFF },
  { href: "/jobs", label: "Jobs", icon: Briefcase, roles: STAFF },
  { href: "/admin/team", label: "Team & users", icon: UsersRound, roles: STAFF },
  { href: "/admin/audit", label: "Audit log", icon: ScrollText, roles: MGR },
  { href: "/admin/settings", label: "Settings", icon: Settings, roles: ["super_admin"] },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifs, setNotifs] = useState<{ count: number; items: any[] }>({ count: 0, items: [] });
  const [pwOpen, setPwOpen] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwErr, setPwErr] = useState<string | null>(null);
  const [pwBusy, setPwBusy] = useState(false);

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (user.role === "candidate") router.replace("/portal");
    else api.get<{ count: number; items: any[] }>("/notifications").then(setNotifs).catch(() => {});
  }, [user, loading, router, path]);
  useEffect(() => setOpen(false), [path]);

  async function changePw(e: React.FormEvent) {
    e.preventDefault();
    setPwBusy(true); setPwErr(null);
    try {
      await api.post("/auth/change-password", { current_password: curPw, new_password: newPw });
      toast("Password updated");
      setPwOpen(false); setCurPw(""); setNewPw("");
    } catch (err: any) { setPwErr(err.message); } finally { setPwBusy(false); }
  }

  if (loading || !user || user.role === "candidate") return <Spinner />;
  const items = NAV.filter((n) => n.roles.includes(user.role));
  const active = (href: string) => path === href || (href !== "/admin" && path.startsWith(href + "/"));

  const sidebar = (
    <nav className="flex h-full flex-col bg-navy-900 text-navy-100">
      <div className="flex items-center gap-2 px-5 py-5 font-semibold text-white">
        <span className="grid h-8 w-8 place-items-center rounded-lg bg-teal-500"><Plane className="h-4 w-4" /></span>
        <div className="leading-tight">Job Agent<div className="text-[11px] font-medium text-teal-300">Agency Edition</div></div>
      </div>
      <div className="flex-1 space-y-0.5 px-3">
        {items.map(({ href, label, icon: Icon }) => (
          <Link key={href} href={href}
            className={cx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
              active(href) ? "bg-navy-700 text-white" : "text-navy-200 hover:bg-navy-800 hover:text-white")}>
            <Icon className={cx("h-4 w-4", active(href) ? "text-teal-300" : "text-navy-400")} />{label}
          </Link>
        ))}
      </div>
      <div className="border-t border-navy-800 p-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="text-sm font-medium text-white">{user.full_name}</div>
            <div className="text-xs text-navy-400">{ROLE_LABEL[user.role]}</div>
          </div>
          <button type="button" onClick={() => setNotifOpen(!notifOpen)} aria-label="Notifications"
            className="relative rounded-lg p-1.5 text-navy-300 hover:bg-navy-800 hover:text-white">
            <Bell className="h-4 w-4" />
            {notifs.count > 0 && <span className="absolute -right-0.5 -top-0.5 grid h-4 min-w-[1rem] place-items-center rounded-full bg-red-500 px-1 text-[10px] font-bold text-white">{notifs.count}</span>}
          </button>
        </div>
        {notifOpen && (
          <div className="mt-2 max-h-48 space-y-1 overflow-y-auto rounded-lg bg-navy-800 p-2 text-xs">
            {!notifs.items.length ? <div className="text-navy-300">No urgent alerts</div> : notifs.items.map((n) => (
              <Link key={n.id} href={n.href} onClick={() => setNotifOpen(false)}
                className="block rounded px-2 py-1 text-navy-100 hover:bg-navy-700">{n.title}</Link>
            ))}
          </div>
        )}
        <div className="mt-3 flex items-center gap-4">
          <button type="button" onClick={() => { setPwErr(null); setPwOpen(true); }} className="flex items-center gap-1.5 text-xs text-navy-300 hover:text-white"><KeyRound className="h-3.5 w-3.5" />Password</button>
          <button type="button" onClick={logout} className="flex items-center gap-1.5 text-xs text-navy-300 hover:text-white"><LogOut className="h-3.5 w-3.5" />Sign out</button>
        </div>
      </div>
    </nav>
  );

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" onClick={() => setOpen(false)}>
          <div className="absolute inset-0 bg-navy-950/40" />
          <aside className="absolute inset-y-0 left-0 w-64" onClick={(e) => e.stopPropagation()}>{sidebar}</aside>
        </div>
      )}
      <div className="lg:pl-60">
        <div className="sticky top-0 z-20 flex items-center gap-3 border-b border-navy-100 bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="h-5 w-5 text-navy-700" /></button>
          <span className="font-semibold text-navy-900">Job Agent</span>
        </div>
        <main className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
      <Modal open={pwOpen} onClose={() => setPwOpen(false)} title="Change password">
        <form onSubmit={changePw} className="space-y-3">
          <Field label="Current password"><Input type="password" required value={curPw} onChange={(e) => setCurPw(e.target.value)} /></Field>
          <Field label="New password" hint="At least 8 characters"><Input type="password" required minLength={8} value={newPw} onChange={(e) => setNewPw(e.target.value)} /></Field>
          <ErrorBox error={pwErr} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setPwOpen(false)}>Cancel</Button>
            <Button type="submit" variant="teal" loading={pwBusy}>Update password</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

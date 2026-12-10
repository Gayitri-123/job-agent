"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Plane, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { homeFor, useAuth } from "@/lib/auth";
import { Button, ErrorBox, Field, Input } from "@/components/ui";

const DEMO = [
  { label: "Super Admin", email: "admin@jobagent.demo", pw: "Admin123!" },
  { label: "Agency Manager", email: "manager@jobagent.demo", pw: "Manager123!" },
  { label: "Executive", email: "aisha@jobagent.demo", pw: "Exec123!" },
  { label: "Candidate", email: "oliver.bennett@example.com", pw: "Candidate123!" },
];

export default function Login() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showDemo, setShowDemo] = useState(false);

  useEffect(() => {
    api.get<{ demo_accounts?: boolean }>("/auth/config").then((c) => setShowDemo(!!c?.demo_accounts)).catch(() => {});
  }, []);

  async function submit(e?: React.FormEvent, em = email, pw = password) {
    e?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const u = await login(em, pw);
      router.replace(homeFor(u.role));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-navy-900 p-12 text-white lg:flex">
        <div className="flex items-center gap-2 text-lg font-semibold">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-teal-500"><Plane className="h-5 w-5" /></span>
          Job Agent <span className="rounded bg-navy-700 px-2 py-0.5 text-xs font-medium text-teal-200">Agency Edition</span>
        </div>
        <div>
          <h1 className="text-4xl font-semibold leading-tight">Prepare more applications.<br />Fabricate nothing.</h1>
          <p className="mt-4 max-w-md text-navy-200">JD-tailored UK CVs, cover letters and application tracking for recruitment executives — with human review, consent checks and a full audit trail.</p>
        </div>
        <div className="flex items-center gap-2 text-sm text-navy-300"><ShieldCheck className="h-4 w-4 text-teal-300" />UK GDPR · role-based access · encrypted candidate data</div>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-semibold text-navy-900">Sign in</h2>
          <p className="mt-1 text-sm text-navy-500">Use your agency account.</p>
          <form onSubmit={submit} className="mt-6 space-y-4">
            <Field label="Email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></Field>
            <Field label="Password"><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
            <ErrorBox error={error} />
            <Button type="submit" className="w-full" loading={busy}>Sign in</Button>
          </form>
          {showDemo && (
            <div className="mt-8 rounded-xl border border-navy-100 bg-white p-4">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-navy-500">Demo accounts</div>
              <div className="grid grid-cols-2 gap-2">
                {DEMO.map((d) => (
                  <Button key={d.email} variant="secondary" size="sm" onClick={() => { setEmail(d.email); setPassword(d.pw); submit(undefined, d.email, d.pw); }}>
                    {d.label}
                  </Button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

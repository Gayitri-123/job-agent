"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Plane, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { homeFor, useAuth } from "@/lib/auth";
import { Check } from "@/components/CandidateForm";
import { Button, ErrorBox, Field, Input, Select, cx } from "@/components/ui";

const DEMO = [
  { label: "Super Admin", email: "admin@jobagent.demo", pw: "Admin123!" },
  { label: "Agency Manager", email: "manager@jobagent.demo", pw: "Manager123!" },
  { label: "Executive", email: "aisha@jobagent.demo", pw: "Exec123!" },
  { label: "Candidate", email: "oliver.bennett@example.com", pw: "Candidate123!" },
];

type AuthCfg = {
  demo_accounts?: boolean;
  needs_setup?: boolean;
  allow_registration?: boolean;
  agency_name?: string;
};

export default function Login() {
  const { login, register, setupAdmin } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register" | "setup">("login");
  const [cfg, setCfg] = useState<AuthCfg>({ allow_registration: true });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [location, setLocation] = useState("");
  const [empType, setEmpType] = useState("full_time");
  const [consentProc, setConsentProc] = useState(false);
  const [consentApps, setConsentApps] = useState(true);
  const [agencyName, setAgencyName] = useState("AIMU Global");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<AuthCfg>("/auth/config").then((c) => {
      setCfg(c || {});
      if (c?.agency_name) setAgencyName(c.agency_name);
      if (c?.needs_setup) setMode("setup");
    }).catch(() => {});
  }, []);

  function switchMode(next: "login" | "register") {
    setMode(next);
    setError(null);
    setPassword("");
    setConfirmPw("");
  }

  async function submitLogin(e?: React.FormEvent, em = email, pw = password) {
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

  async function submitRegister(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password !== confirmPw) {
      setError("Passwords do not match");
      return;
    }
    setBusy(true);
    try {
      const u = await register({
        full_name: fullName,
        email,
        password,
        phone: phone || null,
        location: location || null,
        employment_type: empType,
        consent_processing: consentProc,
        consent_applications: consentApps,
      });
      router.replace(homeFor(u.role));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitSetup(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password !== confirmPw) {
      setError("Passwords do not match");
      return;
    }
    setBusy(true);
    try {
      const u = await setupAdmin({
        agency_name: agencyName,
        full_name: fullName,
        email,
        password,
      });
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
          {cfg.agency_name || "Job Agent"} <span className="rounded bg-navy-700 px-2 py-0.5 text-xs font-medium text-teal-200">UK Recruitment</span>
        </div>
        <div>
          <h1 className="text-4xl font-semibold leading-tight">Prepare more applications.<br />Fabricate nothing.</h1>
          <p className="mt-4 max-w-md text-navy-200">JD-tailored UK CVs, cover letters and application tracking for recruitment executives and candidates — with human review, consent checks and a full audit trail.</p>
        </div>
        <div className="flex items-center gap-2 text-sm text-navy-300"><ShieldCheck className="h-4 w-4 text-teal-300" />UK GDPR · role-based access · encrypted candidate data</div>
      </div>

      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          {mode === "setup" ? (
            <>
              <h2 className="text-2xl font-semibold text-navy-900">Set up Super Admin</h2>
              <p className="mt-1 text-sm text-navy-500">Create the initial administrator login for your agency.</p>
              <form onSubmit={submitSetup} className="mt-6 space-y-4">
                <Field label="Agency name"><Input value={agencyName} onChange={(e) => setAgencyName(e.target.value)} required /></Field>
                <Field label="Your full name"><Input value={fullName} onChange={(e) => setFullName(e.target.value)} required autoComplete="name" /></Field>
                <Field label="Admin email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" /></Field>
                <Field label="Password" hint="At least 8 characters"><Input type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" /></Field>
                <Field label="Confirm password"><Input type="password" minLength={8} value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} required autoComplete="new-password" /></Field>
                <ErrorBox error={error} />
                <Button type="submit" variant="teal" className="w-full" loading={busy}>Create administrator account</Button>
              </form>
            </>
          ) : (
            <>
              {cfg.allow_registration !== false && (
                <div className="mb-6 inline-flex w-full rounded-lg border border-navy-200 bg-white p-1 text-sm">
                  <button type="button" onClick={() => switchMode("login")}
                    className={cx("flex-1 rounded-md py-1.5 font-medium transition-colors", mode === "login" ? "bg-navy-900 text-white" : "text-navy-600 hover:text-navy-900")}>
                    Sign in
                  </button>
                  <button type="button" onClick={() => switchMode("register")}
                    className={cx("flex-1 rounded-md py-1.5 font-medium transition-colors", mode === "register" ? "bg-teal-600 text-white" : "text-navy-600 hover:text-navy-900")}>
                    Create account
                  </button>
                </div>
              )}

              {mode === "login" ? (
                <>
                  <h2 className="text-2xl font-semibold text-navy-900">Sign in</h2>
                  <p className="mt-1 text-sm text-navy-500">Use your agency or candidate portal account.</p>
                  <form onSubmit={submitLogin} className="mt-6 space-y-4">
                    <Field label="Email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></Field>
                    <Field label="Password"><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
                    <ErrorBox error={error} />
                    <Button type="submit" className="w-full" loading={busy}>Sign in</Button>
                  </form>
                  {cfg.allow_registration !== false && (
                    <p className="mt-4 text-center text-sm text-navy-500">
                      New candidate?{" "}
                      <button type="button" onClick={() => switchMode("register")} className="font-medium text-teal-700 hover:underline">
                        Create an account
                      </button>
                    </p>
                  )}
                  {cfg.demo_accounts && (
                    <div className="mt-8 rounded-xl border border-navy-100 bg-white p-4">
                      <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-navy-500">Demo accounts</div>
                      <div className="grid grid-cols-2 gap-2">
                        {DEMO.map((d) => (
                          <Button key={d.email} variant="secondary" size="sm" onClick={() => { setEmail(d.email); setPassword(d.pw); submitLogin(undefined, d.email, d.pw); }}>
                            {d.label}
                          </Button>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              ) : (
                <>
                  <h2 className="text-2xl font-semibold text-navy-900">Create candidate account</h2>
                  <p className="mt-1 text-sm text-navy-500">Register with your email and password to upload your CV and set UK job preferences.</p>
                  <form onSubmit={submitRegister} className="mt-5 space-y-3.5">
                    <Field label="Full name *"><Input value={fullName} onChange={(e) => setFullName(e.target.value)} required autoComplete="name" /></Field>
                    <Field label="Email *"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" /></Field>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Password *" hint="At least 8 characters"><Input type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" /></Field>
                      <Field label="Confirm password *"><Input type="password" minLength={8} value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} required autoComplete="new-password" /></Field>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Location (UK)"><Input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="e.g. London, Manchester" /></Field>
                      <Field label="Job type">
                        <Select value={empType} onChange={(e) => setEmpType(e.target.value)}>
                          <option value="full_time">Full-time</option>
                          <option value="part_time">Part-time</option>
                          <option value="either">Either</option>
                        </Select>
                      </Field>
                    </div>
                    <Field label="Phone (optional)"><Input value={phone} onChange={(e) => setPhone(e.target.value)} autoComplete="tel" /></Field>
                    <div className="space-y-2 pt-1">
                      <Check label="I consent to my personal data being processed to match me with UK roles (UK GDPR)." checked={consentProc} onChange={setConsentProc} />
                      <Check label="I consent to applications being prepared and submitted on my behalf." checked={consentApps} onChange={setConsentApps} />
                    </div>
                    <ErrorBox error={error} />
                    <Button type="submit" variant="teal" className="w-full" loading={busy} disabled={!consentProc}>Create account</Button>
                  </form>
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

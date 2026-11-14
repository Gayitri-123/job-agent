export function fmtDate(iso?: string | null, withTime = false) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-GB", withTime
    ? { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }
    : { day: "2-digit", month: "short", year: "numeric" });
}

export function timeAgo(iso?: string | null) {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export const nf = (n: number | null | undefined) => (n ?? 0).toLocaleString("en-GB");
export const usd = (n: number | null | undefined) => `$${(n ?? 0).toFixed(2)}`;

export const APP_STATUS: Record<string, { label: string; tone: Tone }> = {
  new: { label: "New", tone: "slate" },
  jd_analysed: { label: "JD Analysed", tone: "slate" },
  resume_generated: { label: "Resume Generated", tone: "blue" },
  ready_for_review: { label: "Ready for Review", tone: "amber" },
  applied: { label: "Applied", tone: "teal" },
  pending: { label: "Pending", tone: "blue" },
  interview: { label: "Interview", tone: "violet" },
  rejected: { label: "Rejected", tone: "slate" },
  offer: { label: "Offer", tone: "green" },
  failed: { label: "Failed", tone: "red" },
};

export const BULK_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Pending", tone: "slate" },
  analysing: { label: "Analysing JD", tone: "blue" },
  resume_generated: { label: "Resume Generated", tone: "blue" },
  cover_letter_generated: { label: "Cover Letter Generated", tone: "blue" },
  awaiting_review: { label: "Awaiting Review", tone: "amber" },
  ready_to_apply: { label: "Ready to Apply", tone: "teal" },
  submitted: { label: "Submitted", tone: "green" },
  failed: { label: "Failed", tone: "red" },
};

export type Tone = "slate" | "blue" | "teal" | "amber" | "green" | "red" | "violet" | "navy";

export const splitList = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

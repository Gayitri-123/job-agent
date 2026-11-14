"use client";
import { ApplicationsTable } from "@/components/ApplicationsTable";
import { PageHeader } from "@/components/ui";
import { isManager, useAuth } from "@/lib/auth";

export default function Applications() {
  const { user } = useAuth();
  return (
    <>
      <PageHeader title="Applications" subtitle="Every prepared and submitted application. Applied status requires submission evidence; duplicates are detected by candidate, employer, job reference and URL." />
      <ApplicationsTable title="All applications" showExecutive={isManager(user)} pageSize={50} />
    </>
  );
}

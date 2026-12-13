import { AuditWorkspace } from "@/components/audit/audit-workspace";

export const dynamic = "force-dynamic";

export default async function AuditPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <AuditWorkspace organisationId={organisationId} />;
}

import { ReportsWorkspace } from "@/components/services/reports-workspace";

export const dynamic = "force-dynamic";

export default async function ReportsPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <ReportsWorkspace organisationId={organisationId} />;
}

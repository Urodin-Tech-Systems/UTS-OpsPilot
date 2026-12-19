import { OperationsOverview } from "@/components/operations-overview";

export const dynamic = "force-dynamic";

export default async function OverviewPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <OperationsOverview organisationId={organisationId} />;
}

import { IntegrationsWorkspace } from "@/components/services/integrations-workspace";

export const dynamic = "force-dynamic";

export default async function IntegrationsPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <IntegrationsWorkspace organisationId={organisationId} />;
}

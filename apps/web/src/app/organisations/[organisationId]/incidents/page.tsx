import { IncidentsWorkspace } from "@/components/services/incidents-workspace";

export const dynamic = "force-dynamic";

export default async function IncidentsPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <IncidentsWorkspace organisationId={organisationId} />;
}

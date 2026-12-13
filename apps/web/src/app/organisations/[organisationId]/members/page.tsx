import { MembersWorkspace } from "@/components/members/members-workspace";

export const dynamic = "force-dynamic";

export default async function MembersPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <MembersWorkspace organisationId={organisationId} />;
}

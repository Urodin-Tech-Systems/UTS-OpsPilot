import { NotificationsWorkspace } from "@/components/services/notifications-workspace";

export const dynamic = "force-dynamic";

export default async function NotificationsPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <NotificationsWorkspace organisationId={organisationId} />;
}

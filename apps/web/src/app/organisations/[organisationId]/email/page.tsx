import { EmailAdminWorkspace } from "@/components/services/email-admin-workspace";

export const dynamic = "force-dynamic";

export default async function EmailAdminPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <EmailAdminWorkspace organisationId={organisationId} />;
}

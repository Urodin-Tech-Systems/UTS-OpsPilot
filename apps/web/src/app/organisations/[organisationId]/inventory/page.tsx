import { InventoryWorkspace } from "@/components/inventory/inventory-workspace";

export const dynamic = "force-dynamic";

export default async function InventoryPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <InventoryWorkspace organisationId={organisationId} />;
}

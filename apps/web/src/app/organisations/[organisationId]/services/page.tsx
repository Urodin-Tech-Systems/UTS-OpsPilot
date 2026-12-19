import type { Metadata } from "next";
import { ServicesWorkspace } from "@/components/services/services-workspace";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Services – OpsPilot",
};

export default async function ServicesPage({
  params,
}: {
  params: Promise<{ organisationId: string }>;
}) {
  const { organisationId } = await params;
  return <ServicesWorkspace organisationId={organisationId} />;
}

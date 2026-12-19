import type { Metadata } from "next";
import { OnboardingWorkspace } from "@/components/services/onboarding-workspace";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Onboarding – OpsPilot",
};

interface OnboardingPageProps {
  params: Promise<{ organisationId: string }>;
}

export default async function OnboardingPage({ params }: OnboardingPageProps) {
  const { organisationId } = await params;
  return <OnboardingWorkspace organisationId={organisationId} />;
}

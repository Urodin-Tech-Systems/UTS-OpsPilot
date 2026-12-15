import { AuthenticatedWorkspace } from "@/components/authenticated-workspace";

type HomePageProps = {
  searchParams: Promise<{ auth_error?: string | string[] }>;
};

export default async function Home({ searchParams }: HomePageProps) {
  const params = await searchParams;
  return <AuthenticatedWorkspace authError={params.auth_error === "1"} />;
}

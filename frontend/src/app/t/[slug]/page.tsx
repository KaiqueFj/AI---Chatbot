import { notFound } from "next/navigation";
import { Dashboard } from "@/features/dashboard";
import { tenantSlug } from "@/lib/routes";

export default async function Page({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  if (!tenantSlug.test(slug)) notFound();
  return <Dashboard key={slug} />;
}

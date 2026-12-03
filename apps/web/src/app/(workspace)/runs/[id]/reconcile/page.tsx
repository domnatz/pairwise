import { WorkspaceReview } from "@/features/review/workspace";

export const metadata = { title: "Reconciliation workspace" };
export default async function ReconcilePage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return (
    <WorkspaceReview id={(await params).id} initial={await searchParams} />
  );
}

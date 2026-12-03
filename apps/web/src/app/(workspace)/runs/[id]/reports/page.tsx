import { Reports } from "@/features/reports/reports";

export const metadata = { title: "Reports and audit" };
export default async function ReportsPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return <Reports id={(await params).id} />;
}

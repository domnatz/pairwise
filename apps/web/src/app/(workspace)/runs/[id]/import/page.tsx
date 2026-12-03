import { ImportRun } from "@/features/imports/import-run";

export const metadata = { title: "Data import" };
export default async function ImportPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return <ImportRun id={(await params).id} />;
}

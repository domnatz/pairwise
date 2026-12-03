"use client";

import { useState } from "react";
import { ArrowDownTrayIcon as Icon } from "@heroicons/react/24/outline";
import { Button } from "@/components/ui/button";
import { Feedback } from "@/components/ui/feedback";
import { exportUrl } from "@/lib/api";

export function Download({
  id,
  format,
  title,
  dataset = "results",
}: {
  id: string;
  format: "csv" | "xlsx";
  title: string;
  dataset?: "results" | "audit";
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function download() {
    setBusy(true);
    setError(null);
    try {
      const response = await fetch(exportUrl(id, format, dataset));
      if (!response.ok) throw new Error("Export unavailable.");
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "pairwise-" + dataset + "-" + id + "." + format;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setError("The export could not be downloaded. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div>
      <Button variant="outline" disabled={busy} onClick={download}>
        <Icon width={16} height={16} aria-hidden />
        {busy ? "Preparing…" : title}
      </Button>
      <Feedback error={error} />
    </div>
  );
}

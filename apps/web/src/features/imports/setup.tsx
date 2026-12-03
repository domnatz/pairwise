"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Feedback } from "@/components/ui/feedback";
import { api, message, read } from "@/lib/api";
import { useWorkspace } from "../shell";
import { Steps } from "./steps";

export function Setup() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError(null);
    setBusy(true);
    try {
      const run = read(
        await api.POST("/v1/runs", {
          body: {
            workspace_id: workspace.id,
            name: String(form.get("name")),
            currency: form.get("currency") === "USD" ? "USD" : "PHP",
            from_date: String(form.get("from_date") || "") || null,
            to_date: String(form.get("to_date") || "") || null,
            tolerance: Number(form.get("tolerance")),
          },
        }),
      );
      router.push("/runs/" + run.id + "/import");
    } catch (cause) {
      setError(message(cause));
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div className="page-title">
        <div>
          <Link className="text-link small" href="/dashboard">
            Overview
          </Link>
          <h1>New reconciliation</h1>
          <p>Set the scope before adding your two sources.</p>
        </div>
      </div>
      <Steps active={1} />
      {workspace.role !== "owner" ? (
        <Feedback error="Only the workspace owner can create a run." />
      ) : (
        <form className="panel panel-pad stack" onSubmit={submit}>
          <h2>Run settings</h2>
          <Feedback error={error} />
          <div className="grid-2">
            <label>
              Run name
              <input
                name="name"
                maxLength={120}
                required
                placeholder="November reconciliation"
              />
            </label>
            <label>
              Currency
              <select name="currency">
                <option value="PHP">PHP — Philippine peso</option>
                <option value="USD">USD — US dollar</option>
              </select>
            </label>
            <label>
              Start date (optional)
              <input name="from_date" type="date" />
            </label>
            <label>
              End date (optional)
              <input name="to_date" type="date" />
            </label>
            <label>
              Date tolerance in calendar days
              <input
                name="tolerance"
                type="number"
                required
                min={0}
                max={30}
                defaultValue={3}
              />
            </label>
          </div>
          <p className="small muted">
            You’ll choose each source’s date format and cash-flow direction
            during mapping.
          </p>
          <div className="actions">
            <Button type="submit" disabled={busy}>
              {busy ? "Saving…" : "Continue to upload"}
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}

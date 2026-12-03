"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { PlusIcon, MagnifyingGlassIcon } from "@heroicons/react/24/outline";
import { api, read, type Schema } from "@/lib/api";
import { coverage, label, stamp } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Feedback, Loading } from "@/components/ui/feedback";
import { Pagination } from "@/components/ui/pagination";
import { Breakdown, DashboardMetrics, Unresolved } from "./run-summary";
import { useWorkspace } from "./shell";

const statuses = ["draft", "queued", "running", "completed", "failed"] as const;
type Status = (typeof statuses)[number];

function runLink(run: Schema["RunView"]) {
  return (
    "/runs/" + run.id + (run.status === "completed" ? "/reconcile" : "/import")
  );
}

export function Dashboard() {
  const { workspace, chooseRun } = useWorkspace();
  const [selection, setSelection] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status | "">("");
  const [page, setPage] = useState(1);
  const runs = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs", {
            params: {
              query: {
                workspace: workspace.id,
                search,
                status: status || undefined,
                page,
              },
            },
            signal,
          }),
        ),
      [workspace.id, search, status, page],
    ),
  );
  const current =
    runs.data?.items.find((item) => item.run.id === selection)?.run ??
    runs.data?.items[0]?.run;
  const id = current?.id;
  useEffect(() => {
    if (id) chooseRun(id);
    else if (runs.data?.total === 0 && !search && !status) chooseRun("");
  }, [id, runs.data?.total, search, status, chooseRun]);
  const detail = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}", {
            params: { path: { run_id: id! } },
            signal,
          }),
        ),
      [id],
    ),
    Boolean(id),
  );
  const summary = detail.data?.summary;

  return (
    <div className="stack">
      <section className="stack">
        <div className="between overview-heading">
          <div>
            <h1>Reconciliation overview</h1>
            <p>
              {current?.name ??
                "Compare transactions, resolve exceptions, and track each run."}
            </p>
          </div>
          <div className="actions">
            {runs.data?.items.length ? (
              <select
                aria-label="Selected run"
                value={current?.id ?? ""}
                onChange={(event) => setSelection(event.target.value)}
              >
                {runs.data.items.map(({ run }) => (
                  <option value={run.id} key={run.id}>
                    {run.name}
                  </option>
                ))}
              </select>
            ) : null}
            {workspace.role === "owner" && (
              <Button asChild>
                <Link href="/runs/new">
                  <PlusIcon width={17} height={17} />
                  New reconciliation
                </Link>
              </Button>
            )}
          </div>
        </div>
        {current?.status === "completed" && summary && (
          <DashboardMetrics summary={summary} currency={current.currency} />
        )}
        {current && current.status !== "completed" && (
          <div className="row run-progress">
            <Badge state={current.status} />
            <Link className="button button-light" href={runLink(current)}>
              Open run
            </Link>
          </div>
        )}
      </section>
      {detail.error && (
        <div className="row">
          <Feedback error={detail.error} />
          <Button variant="outline" onClick={detail.reload}>
            Retry summary
          </Button>
        </div>
      )}
      <section className="panel" aria-labelledby="run-list-title">
        <div className="panel-heading">
          <h2 id="run-list-title">Reconciliation runs</h2>
        </div>
        <div className="run-toolbar">
          <div className="controls">
            <label className="search">
              <MagnifyingGlassIcon width={15} height={15} aria-hidden />
              <input
                type="search"
                value={search}
                aria-label="Search runs"
                placeholder="Search runs"
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(1);
                }}
              />
            </label>
            <select
              aria-label="Run status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as Status | "");
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              {statuses.map((value) => (
                <option key={value} value={value}>
                  {label(value)}
                </option>
              ))}
            </select>
          </div>
        </div>
        {runs.error && (
          <div className="panel-pad">
            <Feedback error={runs.error} />
            <Button variant="outline" onClick={runs.reload}>
              Retry
            </Button>
          </div>
        )}
        {runs.loading && !runs.data ? (
          <Loading text="Loading runs…" />
        ) : runs.data?.items.length ? (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Created (UTC)</th>
                    <th>Currency</th>
                    <th>Status</th>
                    <th>Coverage</th>
                    <th>Needs review</th>
                    <th>
                      <span className="sr-only">Open</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {runs.data.items.map(
                    ({ run, coverage: matchCoverage, needs_review }) => (
                      <tr key={run.id}>
                        <td>
                          <Link className="row-link" href={runLink(run)}>
                            {run.name}
                          </Link>
                        </td>
                        <td className="muted">{stamp(run.created_at)}</td>
                        <td>{run.currency}</td>
                        <td>
                          <Badge state={run.status} />
                        </td>
                        <td className="mono">{coverage(matchCoverage)}</td>
                        <td className="mono">
                          {run.status === "completed" ? needs_review : "—"}
                        </td>
                        <td className="right">
                          <Link
                            className="button button-outline"
                            href={runLink(run)}
                            aria-label={"Open " + run.name}
                          >
                            Open
                          </Link>
                        </td>
                      </tr>
                    ),
                  )}
                </tbody>
              </table>
            </div>
            <Pagination
              page={page}
              size={15}
              total={runs.data.total}
              onChange={setPage}
            />
          </>
        ) : (
          !runs.error && (
            <Empty
              title={
                search || status
                  ? "No runs match these filters"
                  : "No reconciliation runs yet"
              }
            >
              {search || status ? (
                <button
                  className="text-link"
                  onClick={() => {
                    setSearch("");
                    setStatus("");
                    setPage(1);
                  }}
                >
                  Clear filters
                </button>
              ) : workspace.role === "owner" ? (
                <Link className="text-link" href="/runs/new">
                  Create your first reconciliation
                </Link>
              ) : (
                "Runs will appear here when the owner creates them."
              )}
            </Empty>
          )
        )}
      </section>
      {summary && current?.status === "completed" && (
        <>
          <Breakdown summary={summary} id={current.id} />
          <Unresolved summary={summary} currency={current.currency} />
        </>
      )}
    </div>
  );
}

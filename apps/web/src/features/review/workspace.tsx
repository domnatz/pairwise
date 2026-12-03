"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { MagnifyingGlassIcon } from "@heroicons/react/24/outline";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Feedback, Loading } from "@/components/ui/feedback";
import { Pagination } from "@/components/ui/pagination";
import { api, read } from "@/lib/api";
import { exceptionLabels, label } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { Download } from "../reports/download";
import { ReviewDetail } from "./detail";
import { RecordTable } from "./record-table";

const states = ["matched", "needs_review", "unmatched", "excluded"] as const;
type RowState = (typeof states)[number];
type Filter = {
  source: "bank" | "internal" | "all";
  status: RowState | "";
  search: string;
  exception: string;
  sort: "date" | "amount" | "score";
  method: "exact" | "fuzzy" | "manual" | "";
  from_date: string;
  to_date: string;
  min_amount: string;
  max_amount: string;
};
const defaults: Filter = {
  source: "bank",
  status: "",
  search: "",
  exception: "",
  sort: "date",
  method: "",
  from_date: "",
  to_date: "",
  min_amount: "",
  max_amount: "",
};

export function WorkspaceReview({
  id,
  initial,
}: {
  id: string;
  initial: Record<string, string | string[] | undefined>;
}) {
  const [filter, setFilter] = useState<Filter>(() => ({
    ...defaults,
    source:
      initial.source === "internal" || initial.source === "all"
        ? initial.source
        : "bank",
    status: states.find((state) => initial.status === state) ?? "",
    exception:
      typeof initial.exception === "string" &&
      initial.exception in exceptionLabels
        ? initial.exception
        : "",
    search: typeof initial.search === "string" ? initial.search : "",
    sort:
      initial.sort === "score" || initial.sort === "amount"
        ? initial.sort
        : "date",
    method:
      initial.method === "exact" ||
      initial.method === "fuzzy" ||
      initial.method === "manual"
        ? initial.method
        : "",
    ...Object.fromEntries(
      (["from_date", "to_date", "min_amount", "max_amount"] as const)
        .filter((key) => typeof initial[key] === "string")
        .map((key) => [key, initial[key]]),
    ),
  }));
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState("");
  const [notice, setNotice] = useState("");
  const run = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}", {
            params: { path: { run_id: id } },
            signal,
          }),
        ),
      [id],
    ),
  );
  const completed = run.data?.run.status === "completed";
  const rows = useQuery(
    useCallback(
      async (signal) =>
        read(
          await api.GET("/v1/runs/{run_id}/records", {
            params: {
              path: { run_id: id },
              query: {
                ...filter,
                status: filter.status || undefined,
                method: filter.method || undefined,
                from_date: filter.from_date || undefined,
                to_date: filter.to_date || undefined,
                min_amount: filter.min_amount || undefined,
                max_amount: filter.max_amount || undefined,
                page,
              },
            },
            signal,
          }),
        ),
      [id, filter, page],
    ),
    completed,
  );

  function apply(next: Filter) {
    setFilter(next);
    setPage(1);
    setSelected("");
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(next))
      if (value && value !== defaults[key as keyof Filter])
        params.set(key, value);
    window.history.replaceState(
      null,
      "",
      params.size ? "?" + params.toString() : window.location.pathname,
    );
  }

  if (run.error)
    return (
      <div className="stack">
        <Feedback error={run.error} />
        <div>
          <Button onClick={run.reload}>Retry</Button>
        </div>
      </div>
    );
  const info = run.data;
  if (!info) return <Loading />;
  return (
    <div className="stack">
      <div className="page-title">
        <div>
          <Link href="/dashboard" className="text-link small">
            Overview
          </Link>
          <h1>{info.run.name}</h1>
          <p>{info.run.currency} · Reconciliation workspace</p>
        </div>
        <div className="actions">
          <Badge state={info.run.status} />
          <Button asChild variant="outline">
            <Link href={"/runs/" + id + "/reports"}>Reports</Link>
          </Button>
          {completed && <Download id={id} format="csv" title="Export CSV" />}
        </div>
      </div>
      {notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}
      {completed ? (
        <section className="panel">
          <div className="tabs" aria-label="Record status">
            {(["", ...states] as const).map((status) => (
              <button
                type="button"
                key={status}
                aria-pressed={filter.status === status}
                onClick={() => apply({ ...filter, status })}
              >
                {status ? label(status) : "All records"}
              </button>
            ))}
          </div>
          <div className="panel-pad controls" style={{ paddingBottom: 7 }}>
            <select
              aria-label="Record source"
              value={filter.source}
              onChange={(event) =>
                apply({
                  ...filter,
                  source: event.target.value as Filter["source"],
                })
              }
            >
              <option value="bank">Bank</option>
              <option value="internal">Internal</option>
              <option value="all">Both sources</option>
            </select>
            <label className="search">
              <MagnifyingGlassIcon width={15} height={15} aria-hidden />
              <input
                aria-label="Search records"
                type="search"
                placeholder="Search records"
                value={filter.search}
                onChange={(event) =>
                  apply({ ...filter, search: event.target.value })
                }
              />
            </label>
            <select
              aria-label="Exception category"
              value={filter.exception}
              onChange={(event) =>
                apply({ ...filter, exception: event.target.value })
              }
            >
              <option value="">All exceptions</option>
              {Object.entries(exceptionLabels).map(([key, value]) => (
                <option value={key} key={key}>
                  {value}
                </option>
              ))}
            </select>
            <select
              aria-label="Sort by"
              value={filter.sort}
              onChange={(event) =>
                apply({ ...filter, sort: event.target.value as Filter["sort"] })
              }
            >
              <option value="date">Date</option>
              <option value="amount">Amount</option>
              <option value="score">Score</option>
            </select>
            <Button
              type="button"
              variant="ghost"
              onClick={() => apply(defaults)}
            >
              Reset
            </Button>
          </div>
          <details
            className="panel-pad"
            style={{ paddingTop: 4, paddingBottom: 4 }}
          >
            <summary className="small">More filters</summary>
            <div className="controls" style={{ marginTop: 8 }}>
              <label>
                From date
                <input
                  type="date"
                  value={filter.from_date}
                  onChange={(event) =>
                    apply({ ...filter, from_date: event.target.value })
                  }
                />
              </label>
              <label>
                To date
                <input
                  type="date"
                  value={filter.to_date}
                  onChange={(event) =>
                    apply({ ...filter, to_date: event.target.value })
                  }
                />
              </label>
              <label>
                Minimum amount
                <input
                  type="number"
                  step=".01"
                  value={filter.min_amount}
                  onChange={(event) =>
                    apply({ ...filter, min_amount: event.target.value })
                  }
                />
              </label>
              <label>
                Maximum amount
                <input
                  type="number"
                  step=".01"
                  value={filter.max_amount}
                  onChange={(event) =>
                    apply({ ...filter, max_amount: event.target.value })
                  }
                />
              </label>
              <label>
                Method
                <select
                  value={filter.method}
                  onChange={(event) =>
                    apply({
                      ...filter,
                      method: event.target.value as Filter["method"],
                    })
                  }
                >
                  <option value="">All</option>
                  <option value="exact">Exact</option>
                  <option value="fuzzy">Fuzzy</option>
                  <option value="manual">Manual</option>
                </select>
              </label>
            </div>
          </details>
          <div className="review-grid">
            <div className="panel">
              {rows.error && (
                <div className="panel-pad">
                  <Feedback error={rows.error} />
                  <Button variant="outline" onClick={rows.reload}>
                    Retry
                  </Button>
                </div>
              )}
              {rows.loading && !rows.data && (
                <Loading text="Loading records…" />
              )}
              {rows.data && (
                <>
                  <RecordTable
                    rows={rows.data.items}
                    selected={selected}
                    showSource={filter.source === "all"}
                    onSelect={setSelected}
                  />
                  <Pagination
                    page={page}
                    size={25}
                    total={rows.data.total}
                    onChange={(next) => {
                      setPage(next);
                      setSelected("");
                    }}
                  />
                </>
              )}
            </div>
            {selected ? (
              <ReviewDetail
                key={selected}
                run={info.run}
                selected={selected}
                onClose={() => setSelected("")}
                onChange={(text) => {
                  setNotice(text);
                  run.reload();
                  rows.reload();
                }}
              />
            ) : (
              <aside className="panel review-detail">
                <Empty title="Select a record">
                  Compare source values and see any available suggestions.
                </Empty>
              </aside>
            )}
          </div>
        </section>
      ) : (
        <section className="panel panel-pad stack">
          <h2>Processing has not finished</h2>
          <p className="muted">
            Review opens after the worker finishes the run.
          </p>
          <div>
            <Button asChild>
              <Link href={"/runs/" + id + "/import"}>View import progress</Link>
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}

import {
  CheckCircleIcon,
  MinusCircleIcon,
  NoSymbolIcon,
  ClockIcon,
} from "@heroicons/react/24/outline";
import Link from "next/link";
import { type Schema } from "@/lib/api";
import { coverage, exceptionLabels, money } from "@/lib/format";

export function Metric({
  name,
  value,
  note,
  currency,
}: {
  name: string;
  value: string;
  note: string;
  currency?: string;
}) {
  return (
    <div className="metric">
      <span className="metric-label">{name}</span>
      <strong className="metric-value">
        {currency && <small>{currency}</small>}
        {value}
      </strong>
      <span className="metric-note">{note}</span>
    </div>
  );
}

export function DashboardMetrics({
  summary,
  currency,
}: {
  summary: Schema["Summary"];
  currency: string;
}) {
  return (
    <div className="run-metrics">
      <Metric
        name="Bank inflows"
        value={money(summary.bank?.inflow ?? "0")}
        currency={currency}
        note={(summary.bank?.eligible ?? 0) + " eligible bank records"}
      />
      <Metric
        name="Internal inflows"
        value={money(summary.internal?.inflow ?? "0")}
        currency={currency}
        note={(summary.internal?.eligible ?? 0) + " eligible internal records"}
      />
      <Metric
        name="Matched coverage"
        value={coverage(summary.coverage)}
        note={(summary.bank?.matched ?? 0) + " bank records matched"}
      />
      <Metric
        name="Needs review"
        value={String(summary.bank?.needs_review ?? 0)}
        note="Bank records"
      />
    </div>
  );
}

export function Unresolved({
  summary,
  currency,
}: {
  summary: Schema["Summary"];
  currency: string;
}) {
  return (
    <div className="balance-strip">
      {(
        [
          ["Unresolved bank", summary.bank],
          ["Unresolved internal", summary.internal],
        ] as const
      ).map(([name, totals]) => (
        <div className="panel balance-item" key={name}>
          <strong>{name}</strong>
          <div className="row balance-value">
            <div>
              <span>Inflow</span>
              {money(totals?.unresolved_inflow, currency)}
            </div>
            <div>
              <span>Outflow</span>
              {money(totals?.unresolved_outflow, currency)}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export function Breakdown({
  summary,
  id,
}: {
  summary: Schema["Summary"];
  id: string;
}) {
  const items = [
    {
      label: "Matched",
      count: summary.bank?.matched ?? 0,
      segment: "matched",
      Icon: CheckCircleIcon,
    },
    {
      label: "Needs review",
      count: summary.bank?.needs_review ?? 0,
      segment: "review",
      Icon: ClockIcon,
    },
    {
      label: "Unmatched",
      count: summary.bank?.unmatched ?? 0,
      segment: "unmatched",
      Icon: MinusCircleIcon,
    },
    {
      label: "Excluded",
      count: summary.bank?.excluded ?? 0,
      segment: "excluded",
      Icon: NoSymbolIcon,
    },
  ];
  const total = items.reduce((sum, item) => sum + item.count, 0);
  return (
    <div className="overview-grid">
      <section className="panel panel-pad">
        <div className="between">
          <h2>Result breakdown</h2>
          <span className="muted small">Bank records</span>
        </div>
        <div className="split-meter" aria-hidden>
          {items.map(
            (item) =>
              item.count > 0 && (
                <span
                  key={item.label}
                  className={"segment-" + item.segment}
                  style={{ width: (item.count / total) * 100 + "%" }}
                />
              ),
          )}
        </div>
        <div className="record-breakdown">
          {items.map(({ Icon, ...item }) => (
            <div key={item.label}>
              <span className="metric-label">
                <Icon width={14} height={14} aria-hidden />
                {item.label}
              </span>
              <strong className="count">{item.count}</strong>
            </div>
          ))}
        </div>
      </section>
      <section className="panel panel-pad">
        <div className="between">
          <h2>Exceptions</h2>
          <span className="muted small">Both sources</span>
        </div>
        <div className="exception-grid">
          {Object.entries(exceptionLabels).map(([key, name]) => (
            <Link
              key={key}
              className="exception-tile"
              href={"/runs/" + id + "/reconcile?source=all&exception=" + key}
            >
              <span>{name}</span>
              <strong>{summary.exceptions?.[key] ?? 0}</strong>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}

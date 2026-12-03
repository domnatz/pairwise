import {
  ExclamationCircleIcon,
  CheckCircleIcon,
  ClockIcon,
  ArrowPathIcon,
  MinusIcon,
} from "@heroicons/react/24/outline";
import { label } from "@/lib/format";

export function Badge({ state }: { state: string }) {
  const Icon = ["matched", "completed", "confirmed"].includes(state)
    ? CheckCircleIcon
    : ["failed", "needs_review"].includes(state)
      ? ExclamationCircleIcon
      : ["queued", "running", "draft"].includes(state)
        ? ClockIcon
        : MinusIcon;
  return (
    <span className={"status-badge state-" + state}>
      <Icon width={13} height={13} aria-hidden />
      {label(state)}
    </span>
  );
}
export function Feedback({ error }: { error: string | null }) {
  return error ? (
    <p className="notice error" role="alert">
      <ExclamationCircleIcon width={17} height={17} aria-hidden />
      {error}
    </p>
  ) : null;
}
export function Loading({ text = "Loading workspace…" }: { text?: string }) {
  return (
    <div className="loading" role="status">
      <ArrowPathIcon width={18} height={18} aria-hidden />
      {text}
    </div>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
    </div>
  );
}

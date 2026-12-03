"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ChevronDownIcon,
  DocumentTextIcon,
  Squares2X2Icon,
  ArrowRightOnRectangleIcon,
  Bars3Icon,
  Square2StackIcon,
  PlusIcon,
  ArrowsRightLeftIcon,
} from "@heroicons/react/24/outline";
import { ApiError, api, message, read, type Schema } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Feedback, Loading } from "@/components/ui/feedback";

type Context = {
  profile: Schema["Profile"];
  workspace: Schema["WorkspaceView"];
  chooseRun: (id: string) => void;
};
const Workspace = createContext<Context | null>(null);
export function useWorkspace() {
  const context = useContext(Workspace);
  if (!context) throw new Error("A workspace is required.");
  return context;
}
export function Brand() {
  return (
    <Image
      src="/pairwise.svg"
      alt="Pairwise"
      width={152}
      height={34}
      className="brand"
    />
  );
}
export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [profile, setProfile] = useState<Schema["Profile"] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [recent, setRecent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const currentRun = path.match(/^\/runs\/([^/]+)\//)?.[1];

  useEffect(() => {
    const controller = new AbortController();
    api
      .GET("/v1/session", { signal: controller.signal })
      .then((result) => {
        const session = read(result);
        if (!controller.signal.aborted) {
          setProfile(session);
          setSelected(localStorage.getItem("pairwise.workspace"));
        }
      })
      .catch((cause) => {
        if (controller.signal.aborted) return;
        if (cause instanceof ApiError && cause.status === 401)
          router.replace("/login");
        else setError(message(cause));
      });
    return () => controller.abort();
  }, [router, attempt, path]);

  const workspace =
    profile?.workspaces.find((item) => item.id === selected) ??
    profile?.workspaces[0];
  const workspaceId = workspace?.id;
  const chooseRun = useCallback(
    (id: string) => {
      if (workspaceId) localStorage.setItem("pairwise.run." + workspaceId, id);
      setRecent(id);
    },
    [workspaceId],
  );
  useEffect(() => {
    if (!workspaceId) return;
    if (currentRun)
      localStorage.setItem("pairwise.run." + workspaceId, currentRun);
    const timer = setTimeout(
      () => setRecent(localStorage.getItem("pairwise.run." + workspaceId)),
      0,
    );
    return () => clearTimeout(timer);
  }, [workspaceId, currentRun, path]);

  async function signOut() {
    try {
      read(await api.DELETE("/v1/session"));
      router.replace("/login");
    } catch (cause) {
      setError(message(cause));
    }
  }

  if (!profile)
    return (
      <main className="screen-center">
        {error ? (
          <>
            <Feedback error={error} />
            <Button
              onClick={() => {
                setError(null);
                setAttempt((value) => value + 1);
              }}
            >
              Retry
            </Button>
          </>
        ) : (
          <Loading />
        )}
      </main>
    );
  if (!workspace)
    return (
      <main className="screen-center">
        <Brand />
        <p>No workspace is assigned to this account.</p>
        <Button onClick={signOut}>Sign out</Button>
      </main>
    );

  const runId = currentRun ?? recent;
  const items = [
    {
      label: "Overview",
      href: "/dashboard",
      Icon: Squares2X2Icon,
      active: path === "/dashboard",
    },
    ...(workspace.role === "owner"
      ? [
          {
            label: "New reconciliation",
            href: "/runs/new",
            Icon: PlusIcon,
            active: path === "/runs/new" || path.endsWith("/import"),
          },
        ]
      : []),
    {
      label: "Workspace",
      href: runId ? "/runs/" + runId + "/reconcile" : null,
      Icon: ArrowsRightLeftIcon,
      active: path.endsWith("/reconcile"),
    },
    {
      label: "Reports",
      href: runId ? "/runs/" + runId + "/reports" : null,
      Icon: DocumentTextIcon,
      active: path.endsWith("/reports"),
    },
  ];
  return (
    <Workspace.Provider value={{ profile, workspace, chooseRun }}>
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <div className="app-shell">
        <aside className="sidebar">
          <Link href="/dashboard" className="brand-link">
            <Brand />
          </Link>
          <Button
            className="mobile-menu"
            variant="outline"
            aria-label="Navigation menu"
            aria-controls="main-navigation"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <Bars3Icon width={18} height={18} aria-hidden />
          </Button>
          <nav
            id="main-navigation"
            className="primary-nav"
            data-open={menuOpen}
            aria-label="Main navigation"
          >
            {items.map(({ label, href, Icon, active }) =>
              href ? (
                <Link
                  key={label}
                  href={href}
                  onClick={() => setMenuOpen(false)}
                  aria-current={active ? "page" : undefined}
                >
                  <Icon width={17} height={17} aria-hidden />
                  {label}
                </Link>
              ) : (
                <span key={label} aria-disabled="true">
                  <Icon width={17} height={17} aria-hidden />
                  {label}
                </span>
              ),
            )}
          </nav>
          <label className="workspace-selector">
            <span className="workspace-icon">
              <Square2StackIcon width={16} height={16} aria-hidden />
            </span>
            <span>
              <span className="workspace-caption">Workspace</span>
              <span className="workspace-name">{workspace.name}</span>
            </span>
            <ChevronDownIcon width={15} height={15} aria-hidden />
            <select
              aria-label="Workspace"
              value={workspace.id}
              onChange={(event) => {
                localStorage.setItem("pairwise.workspace", event.target.value);
                setRecent(null);
                setSelected(event.target.value);
                router.push("/dashboard");
              }}
            >
              {profile.workspaces.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </aside>
        <div className="app-main">
          <header className="topbar">
            <div className="breadcrumb">
              <span>{workspace.name}</span>
              <span aria-hidden>/</span>
              <strong>
                {items.find((item) => item.active)?.label ?? "Reconciliation"}
              </strong>
            </div>
            <div className="account">
              <span className="avatar" aria-hidden>
                {profile.demo ? "G" : profile.email[0]?.toUpperCase()}
              </span>
              <div className="account-name">
                <strong>
                  {profile.demo
                    ? "Guest reviewer"
                    : profile.email.split("@")[0]}
                </strong>
                <span>{profile.demo ? "Demo workspace" : workspace.role}</span>
              </div>
              <Button
                variant="ghost"
                onClick={signOut}
                aria-label="Sign out"
                title="Sign out"
              >
                <ArrowRightOnRectangleIcon width={17} height={17} />
              </Button>
            </div>
          </header>
          <main id="content" className="content">
            <Feedback error={error} />
            {children}
          </main>
        </div>
      </div>
    </Workspace.Provider>
  );
}

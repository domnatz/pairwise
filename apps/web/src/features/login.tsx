"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Feedback, Loading } from "@/components/ui/feedback";
import { api, message, read } from "@/lib/api";
import { Brand } from "./shell";

export function Login() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [privateMode, setPrivateMode] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const entry = useRef<{ attempt: number; pending: Promise<boolean> } | null>(
    null,
  );

  useEffect(() => {
    if (entry.current?.attempt !== attempt) {
      const pending = api.POST("/v1/session/demo").then((result) => {
        if (result.response.status === 404) return false;
        read(result);
        return true;
      });
      entry.current = { attempt, pending };
    }
    let active = true;
    entry.current.pending
      .then((opened) => {
        if (!active) return;
        if (opened) router.replace("/dashboard");
        else setPrivateMode(true);
      })
      .catch((cause) => {
        if (active) setError(message(cause));
      });
    return () => {
      active = false;
    };
  }, [attempt, router]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      read(
        await api.POST("/v1/session", {
          body: {
            email: String(data.get("email")),
            password: String(data.get("password")),
          },
        }),
      );
      router.replace("/dashboard");
    } catch (cause) {
      setError(message(cause));
      setBusy(false);
    }
  }
  if (!privateMode)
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
              Try again
            </Button>
          </>
        ) : (
          <Loading text="Opening Pairwise…" />
        )}
      </main>
    );
  return (
    <main className="login">
      <section className="login-card">
        <Brand />
        <div>
          <h1>Sign in</h1>
          <p className="muted">Access your reconciliation workspace.</p>
        </div>
        <Feedback error={error} />
        <form className="stack" onSubmit={submit}>
          <label>
            Email
            <input required type="email" name="email" autoComplete="username" />
          </label>
          <label>
            Password
            <input
              required
              type="password"
              name="password"
              autoComplete="current-password"
            />
          </label>
          <Button type="submit" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      </section>
    </main>
  );
}

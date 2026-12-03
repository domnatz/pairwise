"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, message } from "./api";

export function useQuery<T>(
  query: (signal: AbortSignal) => Promise<T>,
  enabled = true,
) {
  const router = useRouter();
  const [revision, changeRevision] = useState(0);
  const [state, setState] = useState<{
    query: typeof query;
    revision: number;
    data?: T;
    error?: string;
  }>();
  const reload = useCallback(() => changeRevision((value) => value + 1), []);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    query(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ query, revision, data });
      })
      .catch((cause) => {
        if (controller.signal.aborted) return;
        if (cause instanceof ApiError && cause.status === 401)
          router.replace("/login");
        setState({ query, revision, error: message(cause) });
      });
    return () => controller.abort();
  }, [query, enabled, revision, router]);
  const matching = enabled && state?.query === query ? state : undefined;
  return {
    data: matching?.data,
    error: matching?.error ?? null,
    reload,
    loading: enabled && matching?.revision !== revision,
  };
}

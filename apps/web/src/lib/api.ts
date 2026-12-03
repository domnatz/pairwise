import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export const api = createClient<paths>({ baseUrl: "/api", cache: "no-store" });
export type Schema = components["schemas"];

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
  }
}
export function read<T>(result: {
  data?: T;
  error?: unknown;
  response: Response;
}): T {
  if (result.response.ok) return result.data as T;
  const detail = (result.error as { detail?: unknown } | undefined)?.detail;
  const reason = Array.isArray(detail)
    ? detail.find((item) => typeof item?.msg === "string")?.msg
    : detail;
  throw new ApiError(
    typeof reason === "string"
      ? reason.replace(/^Value error, /, "")
      : "The request could not be completed. Try again.",
    result.response.status,
  );
}
export function message(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : "The connection to Pairwise was interrupted. Try again.";
}
export function exportUrl(
  id: string,
  format: "csv" | "xlsx",
  dataset = "results",
) {
  return (
    "/api/v1/runs/" + id + "/export?" + new URLSearchParams({ format, dataset })
  );
}

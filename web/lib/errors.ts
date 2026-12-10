import { ApiError } from "@/lib/api";

/**
 * Plain-language version of a failed request. Server details (already readable via
 * formatDetail) are kept for 4xx; 5xx and network failures get a fixed sentence
 * so stack traces never reach the screen.
 */
export function friendlyError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 401 || e.status === 403) return "You don't have access to do that.";
    if (e.status === 404) return "That no longer exists. Refresh and try again.";
    if (e.status >= 500) return "The server hit a problem. Try again in a moment.";
    return e.message || "That didn't work. Try again.";
  }
  if (e instanceof TypeError) return "Can't reach the server. Check that Novel OS is still running.";
  if (e instanceof Error && e.message) return e.message;
  return "Something went wrong. Try again.";
}

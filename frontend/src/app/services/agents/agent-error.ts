import { HttpErrorResponse } from "@angular/common/http";

/** Short, user-facing error text for agent requests; never raw provider errors (N12). */
export function agentErrorMessage(error: HttpErrorResponse, agentName: string): string {
  if (error.status === 429) {
    return "Too many AI requests. Please wait a minute and try again.";
  }
  if (error.status === 0) {
    return "The WebCorC server cannot be reached. Your diagram is unchanged.";
  }
  const message = error.error?.message;
  return typeof message === "string" && message
    ? message
    : `The ${agentName} is currently unavailable. Your diagram is unchanged.`;
}

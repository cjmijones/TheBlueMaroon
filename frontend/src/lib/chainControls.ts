import { api } from "./api";

export async function withChainSubmissionAvailable<T>(guardScope: () => void, action: () => Promise<T>): Promise<T> {
  let available: unknown;
  try {
    const response = await api.get<{ submissions_available?: unknown; recovery_available?: unknown }>("/chain-actions/status", {
      headers: { "Cache-Control": "no-cache" },
    });
    available = response.data?.submissions_available === true && response.data?.recovery_available === true;
  } catch {
    throw new Error("Unable to check whether mint and vault submissions are available. Try again later.");
  }
  if (available !== true) throw new Error("New mint and vault submissions are temporarily unavailable. Try again later.");
  guardScope();
  return action();
}

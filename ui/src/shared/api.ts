/** Talks to the server. Every change carries a header that other websites cannot send. */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

let whenSignedOut: () => void = () => {};

export function onSignedOut(callback: () => void) {
  whenSignedOut = callback;
}

export async function api<T = void>(method: Method, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  const headers: Record<string, string> = { "X-Prior-Auth": "1" };
  if (!form) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: form ? body : body === undefined ? null : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The server cannot be reached. Check your connection and try again.");
  }
  const text = await response.text();
  const answer: unknown = text ? readJson(text) : undefined;
  if (response.ok) return answer as T;
  if (response.status === 401 && !path.startsWith("/session")) whenSignedOut();
  throw new ApiError(response.status, messageIn(answer));
}

function readJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function messageIn(answer: unknown): string {
  if (answer && typeof answer === "object" && "detail" in answer) return String(answer.detail);
  return "Something went wrong. Try again.";
}

export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}

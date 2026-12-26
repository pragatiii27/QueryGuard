/** Talks to the API. The access token stays in memory, so page scripts cannot find it in storage. */

export type User = { id: string; email: string; display_name: string };
type Session = { access_token: string; user: User };

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: string[];

  constructor(status: number, code: string, message: string, fields: string[] = []) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

type Options = { method?: string; body?: unknown; workspaceId?: string };

let accessToken: string | null = null;
let refreshing: Promise<User | null> | null = null;
let onSignedOut: () => void = () => {};

export function setSignedOutHandler(handler: () => void) {
  onSignedOut = handler;
}

function startSession(session: Session): User {
  accessToken = session.access_token;
  return session.user;
}

async function send(path: string, { method = "GET", body, workspaceId }: Options) {
  const headers: Record<string, string> = {};
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (workspaceId) headers["X-Workspace-Id"] = workspaceId;
  try {
    return await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline", "The server is not answering. Please try again.");
  }
}

async function toError(response: Response): Promise<ApiError> {
  const payload = await response.json().catch(() => null);
  const error = payload?.error;
  if (!error) return new ApiError(response.status, "unknown", "The server is not answering.");
  const fields = (error.details ?? []).map((d: { field: string }) => d.field.replace("body.", ""));
  return new ApiError(response.status, error.code, error.message, fields);
}

async function read<T>(response: Response): Promise<T> {
  if (!response.ok) throw await toError(response);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/**
 * Use the cookie to get a new access token. Returns null when nobody is signed in.
 * Calls made at the same time share one request, because each cookie works once.
 */
export function refreshSession(): Promise<User | null> {
  refreshing ??= (async () => {
    const response = await send("/auth/refresh", { method: "POST" });
    if (response.status === 401) {
      accessToken = null;
      return null;
    }
    return startSession(await read<Session>(response));
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  let response = await send(path, options);
  if (response.status === 401) {
    // Access tokens last 15 minutes. Get a new one and try once more.
    if (await refreshSession()) response = await send(path, options);
    if (response.status === 401) onSignedOut();
  }
  return read<T>(response);
}

export async function signIn(email: string, password: string): Promise<User> {
  const body = { email, password };
  return startSession(await read(await send("/auth/login", { method: "POST", body })));
}

export async function register(name: string, email: string, password: string): Promise<User> {
  const body = { display_name: name, email, password };
  return startSession(await read(await send("/auth/register", { method: "POST", body })));
}

export async function changePassword(current: string, next: string): Promise<void> {
  const body = { current_password: current, new_password: next };
  startSession(await api<Session>("/auth/change-password", { method: "POST", body }));
}

export async function signOut(): Promise<void> {
  await read(await send("/auth/logout", { method: "POST" }));
  accessToken = null;
}

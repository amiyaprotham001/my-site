export type JobStatus =
  | "uploading"
  | "pending"
  | "downloading"
  | "conversion_pending"
  | "converting"
  | "completed"
  | "failed"
  | "cancelled";

export type OutputFormat =
  | "original"
  | "mp4"
  | "webm"
  | "mkv"
  | "mp3"
  | "m4a"
  | "wav"
  | "flac"
  | "opus"
  | "srt"
  | "vtt"
  | "subtitle_srt"
  | "subtitle_vtt"
  | "thumb_jpg"
  | "thumb_png";

export interface User {
  id: string;
  email: string;
  is_admin: boolean;
}

export interface Job {
  id: string;
  provider: string;
  output_format: OutputFormat;
  status: JobStatus;
  progress: number;
  output_bytes: number | null;
  error_code: string | null;
  file_expires_at: string | null;
  file_expired: boolean;
  created_at: string;
  completed_at: string | null;
}

export interface AdminUser extends User {
  suspended: boolean;
  daily_job_limit: number;
  storage_quota_bytes: number;
  created_at: string;
}

export interface AuditLog {
  id: string;
  actor_id: string | null;
  action: string;
  created_at: string;
}

export interface Provider {
  name: string;
  policy: string;
}

export interface AdminHealth {
  active_jobs: number;
  checked_at: string;
  totp_enabled: boolean;
}

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";

export function apiErrorDetail(body: unknown): string | undefined {
  if (body === null || typeof body !== "object") return undefined;

  if ("detail" in body && typeof body.detail === "string") return body.detail;
  if ("message" in body && typeof body.message === "string") return body.message;

  if ("detail" in body && Array.isArray(body.detail)) {
    const messages = body.detail.map((item: unknown) => {
      if (item === null || typeof item !== "object") return undefined;
      const entry = item as { loc?: unknown; msg?: unknown };
      if (typeof entry.msg !== "string") return undefined;
      const location = Array.isArray(entry.loc)
        ? entry.loc.filter((part): part is string | number => typeof part === "string" || typeof part === "number").join(" → ")
        : "";
      return location ? location + ": " + entry.msg : entry.msg;
    }).filter((message): message is string => Boolean(message));

    if (messages.length) return messages.join("; ");
  }

  return undefined;
}

async function readErrorMessage(response: Response): Promise<string> {
  const raw = await response.text().catch(() => "");
  if (raw) {
    try {
      const detail = apiErrorDetail(JSON.parse(raw) as unknown);
      if (detail) return detail;
    } catch {
      // Some proxy and request-limit responses are intentionally plain text.
    }
    const plainText = raw.trim();
    if (plainText && plainText.length <= 240 && !plainText.startsWith("<")) return plainText;
  }

  if (response.status === 401) return "Your session has expired. Please sign in again.";
  if (response.status === 403) return "You do not have permission to perform this action.";
  if (response.status === 404) return "The requested item could not be found.";
  if (response.status === 413) return "This file or request is larger than the allowed limit.";
  if (response.status >= 500) return "The service is temporarily unavailable. Please try again.";
  return "Request failed (" + response.status + ")";
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(API_BASE + path, {
      ...init,
      credentials: "same-origin",
      headers,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("Unable to reach the service. Check your connection and try again.");
  }

  if (!response.ok) throw new Error(await readErrorMessage(response));
  if (response.status === 204) return undefined as T;

  const body = await response.text();
  if (!body) return undefined as T;
  try {
    return JSON.parse(body) as T;
  } catch {
    throw new Error("The service returned an unreadable response. Please try again.");
  }
}

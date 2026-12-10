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
  if (
    body !== null &&
    typeof body === "object" &&
    "detail" in body &&
    typeof body.detail === "string"
  ) {
    return body.detail;
  }
  return undefined;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "same-origin",
    headers,
  });
  if (!response.ok) {
    let detail: string | undefined;
    try {
      detail = apiErrorDetail(await response.json());
    } catch {
      detail = undefined;
    }
    throw new Error(detail ?? `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  API_BASE,
  apiErrorDetail,
  apiRequest as request,
  type Job,
  type User,
} from "../lib/api";

const activeStatuses = new Set(["uploading", "pending", "downloading", "conversion_pending", "converting"]);

type UploadKind = "subtitle" | "audio" | "video" | "unknown";
type UploadFormatChoice = { value: string; label: string };

function getUploadKind(file: File | null): UploadKind {
  if (!file) return "unknown";
  const name = file.name.toLowerCase();
  if (/\.(srt|vtt)$/.test(name)) return "subtitle";
  if (file.type.startsWith("audio/") || /\.(mp3|m4a|wav|flac|opus|ogg|aac|aiff|wma)$/.test(name)) return "audio";
  if (file.type.startsWith("video/") || /\.(mp4|m4v|mov|avi|mpeg|mpg|mkv|webm|3gp|ts)$/.test(name)) return "video";
  return "unknown";
}

function getDefaultUploadFormat(file: File | null): string {
  const kind = getUploadKind(file);
  if (kind === "subtitle") return file?.name.toLowerCase().endsWith(".vtt") ? "vtt" : "srt";
  return kind === "audio" ? "mp3" : "mp4";
}

const uploadFormats: Record<UploadKind, UploadFormatChoice[]> = {
  subtitle: [
    { value: "srt", label: "SRT subtitle" },
    { value: "vtt", label: "WebVTT subtitle" },
  ],
  audio: [
    { value: "mp3", label: "MP3 audio" },
    { value: "m4a", label: "M4A audio" },
    { value: "wav", label: "WAV audio" },
    { value: "flac", label: "FLAC audio" },
    { value: "opus", label: "Opus audio" },
    { value: "original", label: "Keep original" },
  ],
  video: [
    { value: "mp4", label: "MP4 video" },
    { value: "webm", label: "WebM video" },
    { value: "mkv", label: "MKV video" },
    { value: "mp3", label: "MP3 audio" },
    { value: "m4a", label: "M4A audio" },
    { value: "wav", label: "WAV audio" },
    { value: "flac", label: "FLAC audio" },
    { value: "opus", label: "Opus audio" },
    { value: "subtitle_srt", label: "Extract subtitles (SRT)" },
    { value: "subtitle_vtt", label: "Extract subtitles (WebVTT)" },
    { value: "thumb_jpg", label: "Thumbnail (JPEG)" },
    { value: "thumb_png", label: "Thumbnail (PNG)" },
    { value: "original", label: "Keep original" },
  ],
  unknown: [
    { value: "mp4", label: "MP4 video" },
    { value: "mp3", label: "MP3 audio" },
    { value: "original", label: "Keep original" },
  ],
};

function formatJobDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : date.toLocaleString();
}

export default function Home() {
  const [user, setUser] = useState<User | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobsError, setJobsError] = useState("");
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [url, setUrl] = useState("");
  const [format, setFormat] = useState("original");
  const [authorized, setAuthorized] = useState(false);
  const [busy, setBusy] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [notice, setNotice] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadFormat, setUploadFormat] = useState("mp4");
  const [uploadAuthorized, setUploadAuthorized] = useState(false);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [uploadNotice, setUploadNotice] = useState("");
  const uploadRequest = useRef<XMLHttpRequest | null>(null);
  const uploadInput = useRef<HTMLInputElement | null>(null);
  const streams = useRef<Map<string, EventSource>>(new Map());
  const refreshJobsSequence = useRef(0);

  const clearPrivateJobs = useCallback(() => {
    // Invalidate responses already in flight before clearing private state.
    refreshJobsSequence.current += 1;
    setJobs([]);
    for (const stream of streams.current.values()) stream.close();
    streams.current.clear();
  }, []);

  const refreshJobs = useCallback(async () => {
    const sequence = ++refreshJobsSequence.current;
    try {
      const currentJobs = await request<Job[]>("/jobs");
      if (sequence === refreshJobsSequence.current) {
        setJobs(currentJobs);
        setJobsError("");
      }
    } catch (error) {
      if (sequence === refreshJobsSequence.current) {
        if (error instanceof Error && error.message === "Authentication required") {
          clearPrivateJobs();
          setUser(null);
        } else {
          setJobsError(error instanceof Error ? error.message : "Could not refresh your jobs.");
        }
      }
    }
  }, [clearPrivateJobs]);

  useEffect(() => {
    let mounted = true;
    request<User>("/auth/me")
      .then((account) => { if (mounted) setUser(account); })
      .catch(() => { if (mounted) setUser(null); })
      .finally(() => { if (mounted) setAuthLoading(false); });
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    if (!user) return;
    const initial = window.setTimeout(() => void refreshJobs(), 0);
    const interval = window.setInterval(() => void refreshJobs(), 10_000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(interval);
    };
  }, [user, refreshJobs]);

  useEffect(() => {
    const active = new Set(jobs.filter((job) => activeStatuses.has(job.status)).map((job) => job.id));
    for (const [id, stream] of streams.current) {
      if (!active.has(id)) {
        stream.close();
        streams.current.delete(id);
      }
    }
    for (const id of active) {
      if (streams.current.has(id)) continue;
      const stream = new EventSource(`${API_BASE}/jobs/${id}/events`);
      stream.addEventListener("job", (event) => {
        const updated = JSON.parse((event as MessageEvent<string>).data) as Job;
        setJobs((items) => items.map((job) => (job.id === updated.id ? updated : job)));
      });
      // EventSource retries transient network failures automatically.
      // Closing it here would permanently disable that browser-managed reconnect.
      streams.current.set(id, stream);
    }
  }, [jobs]);

  useEffect(
    () => () => {
      for (const stream of streams.current.values()) stream.close();
      uploadRequest.current?.abort();
    },
    [],
  );

  async function handleAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    try {
      const account = await request<User>(`/auth/${authMode}`, {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          ...(authMode === "register" ? { invite_code: inviteCode } : {}),
          ...(authMode === "login" && totpCode ? { totp_code: totpCode } : {}),
        }),
      });
      setUser(account);
      setNotice("");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not authenticate");
    } finally {
      setBusy(false);
    }
  }

  async function submitJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    try {
      await request<Job>("/jobs", {
        method: "POST",
        body: JSON.stringify({ url, output_format: format, authorized }),
      });
      setUrl("");
      setAuthorized(false);
      await refreshJobs();
      setNotice("Added to your private queue.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not create job");
    } finally {
      setBusy(false);
    }
  }

  async function submitUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!uploadFile) return;
    setUploadBusy(true);
    setUploadProgress(0);
    setUploadNotice("");
    const formData = new FormData();
    formData.append("file", uploadFile);
    formData.append("output_format", uploadFormat);
    formData.append("authorized", String(uploadAuthorized));

    try {
      await new Promise<Job>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        uploadRequest.current = xhr;
        xhr.open("POST", `${API_BASE}/uploads`);
        xhr.withCredentials = true;
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable) {
            setUploadProgress(Math.round((event.loaded / event.total) * 100));
          }
        };
        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            try {
              resolve(JSON.parse(xhr.responseText) as Job);
            } catch {
              reject(new Error("The server returned an invalid upload response"));
            }
            return;
          }
          let message = `Upload failed (${xhr.status})`;
          try {
            message = apiErrorDetail(JSON.parse(xhr.responseText)) ?? message;
          } catch {
          }
          reject(new Error(message));
        };
        xhr.onerror = () => reject(new Error("Network error while uploading"));
        xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
        xhr.send(formData);
      });
      setUploadFile(null);
      setUploadAuthorized(false);
      setUploadProgress(null);
      if (uploadInput.current) uploadInput.current.value = "";
      await refreshJobs();
      setUploadNotice("Upload complete and added to your private queue.");
    } catch (error) {
      setUploadProgress(null);
      if (error instanceof DOMException && error.name === "AbortError") {
        setUploadNotice("Upload cancelled.");
      } else {
        setUploadNotice(error instanceof Error ? error.message : "Could not upload this file");
      }
    } finally {
      uploadRequest.current = null;
      setUploadBusy(false);
    }
  }

  function cancelUpload() {
    uploadRequest.current?.abort();
  }

  async function jobAction(id: string, action: "cancel" | "retry") {
    try {
      await request<Job>(`/jobs/${id}/${action}`, { method: "POST", body: "{}" });
      await refreshJobs();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : `Could not ${action} job`);
    }
  }

  async function deleteJob(id: string) {
    if (!window.confirm("Delete this job and its temporary media?")) return;
    try {
      await request<void>(`/jobs/${id}`, { method: "DELETE" });
      await refreshJobs();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not delete job");
    }
  }

  async function signOut() {
    setSigningOut(true);
    setNotice("");
    try {
      await request<void>("/auth/logout", { method: "POST", body: "{}" });
      clearPrivateJobs();
      setUser(null);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not sign out");
    } finally {
      setSigningOut(false);
    }
  }

  if (authLoading) {
    return (
      <main className="auth-page" aria-busy="true" aria-live="polite">
        <section className="auth-card auth-loading" role="status">
          <span className="brand-mark" aria-hidden="true">O</span>
          <h1>Opening your workspace…</h1>
          <p className="muted">Checking your secure session. This should only take a moment.</p>
          <div className="loading-bar" aria-hidden="true"><span /></div>
        </section>
      </main>
    );
  }

  if (!user) {
    return (
      <main className="auth-page">
        <section className="auth-card">
          <Link className="brand" href="/">
            <span className="brand-mark">O</span>
            <span>open media<span className="brand-muted">hub</span></span>
          </Link>
          <p className="eyebrow">PRIVATE BY DESIGN</p>
          <h1>{authMode === "login" ? "Welcome back." : "Create your account."}</h1>
          <p className="muted">Access is invite-only. Media processing is limited to sources you are authorized to use.</p>
          <form onSubmit={handleAuth} className="stack">
            <label>
              Email address
              <input autoComplete="email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
            </label>
            <label>
              Password
              <input
                autoComplete={authMode === "login" ? "current-password" : "new-password"}
                type="password"
                minLength={12}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </label>
            {authMode === "login" && (
              <label>
                Authenticator code <span className="muted">(optional for accounts with 2FA enabled)</span>
                <input
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  value={totpCode}
                  onChange={(event) => setTotpCode(event.target.value)}
                />
              </label>
            )}
            {authMode === "register" && (
              <label>
                Invitation code
                <input value={inviteCode} onChange={(event) => setInviteCode(event.target.value)} required />
              </label>
            )}
            {notice && <p className="notice" role="alert">{notice}</p>}
            <button className="button button-primary full" disabled={busy}>
              {busy ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>
          <button className="text-button" onClick={() => { setNotice(""); setAuthMode(authMode === "login" ? "register" : "login"); }}>
            {authMode === "login" ? "Have an invitation? Create an account" : "Already have an account? Sign in"}
          </button>
          <p className="security-note"><span className="status-dot" /> Registration is disabled until an administrator configures invitations.</p>
        </section>
      </main>
    );
  }

  const activeJobs = jobs.filter((job) => activeStatuses.has(job.status));
  const historyJobs = jobs.filter((job) => !activeStatuses.has(job.status));
  const activeCount = activeJobs.length;
  const completedCount = jobs.filter((job) => job.status === "completed").length;
  const renderJob = (job: Job) => {
    const progress = Math.max(0, Math.min(100, Number.isFinite(job.progress) ? job.progress : 0));
    const isAudio = ["mp3", "m4a", "wav", "flac", "opus"].includes(job.output_format);
    return (
      <article className="job-row" key={job.id}>
        <div className={"job-file " + (job.status === "completed" ? "complete" : "")} aria-hidden="true">{isAudio ? "♫" : "▣"}</div>
        <div className="job-info">
          <strong>{job.provider === "direct" ? "Direct media" : job.provider}</strong>
          <span>{job.output_format.toUpperCase()} · {formatJobDate(job.created_at)}</span>
          {activeStatuses.has(job.status) && (
            <div className="progress-track" role="progressbar" aria-label={"Job progress: " + progress + "%"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}>
              <span style={{ width: progress + "%" }} />
            </div>
          )}
          {job.error_code && <span className="job-error">{job.error_code.replaceAll("_", " ")}</span>}
        </div>
        <div className="job-status">
          <span className={"status-pill status-" + job.status}>{job.status.replaceAll("_", " ")}</span>
          {activeStatuses.has(job.status) && <button type="button" className="small-action" onClick={() => void jobAction(job.id, "cancel")}>Cancel</button>}
          {job.status === "failed" && <button type="button" className="small-action" onClick={() => void jobAction(job.id, "retry")}>Retry</button>}
          {job.status === "completed" && !job.file_expired && <a className="download-link" href={API_BASE + "/jobs/" + job.id + "/file"} download>Download <span aria-hidden="true">→</span></a>}
          <button type="button" className="small-action" onClick={() => void deleteJob(job.id)}>Delete</button>
          {job.file_expired && <span className="expired-label">File expired</span>}
        </div>
      </article>
    );
  };

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <Link className="brand" href="/">
          <span className="brand-mark">O</span>
          <span>open media<span className="brand-muted">hub</span></span>
        </Link>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="nav-list" aria-label="Main navigation">
          <a className="nav-item selected" href="#downloader"><span>↗</span> Downloader</a>
          <a className="nav-item" href="#queue"><span>◷</span> Queue <small>{activeCount}</small></a>
          <a className="nav-item" href="#history"><span>▤</span> History</a>
          {user.is_admin && <Link className="nav-item" href="/admin"><span>⚙</span> Administration</Link>}
        </nav>
        <div className="sidebar-bottom">
          <div className="privacy-card">
            <span className="privacy-icon">◈</span>
            <strong>Your files, temporary.</strong>
            <p>Completed media is automatically removed according to your workspace retention policy.</p>
          </div>
          <div className="account-row">
            <span className="avatar">{user.email.slice(0, 1).toUpperCase()}</span>
            <span className="account-email">{user.email}</span>
            <button className="icon-button" aria-label="Sign out" disabled={signingOut} onClick={() => void signOut()}>↗</button>
          </div>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <div className="breadcrumb">Workspace <span>/</span> Downloader</div>
          <div className="topbar-right">
            <span className="secure-label"><span className="status-dot" /> Secure session</span>
            <span className="avatar small" aria-hidden="true">{user.email.slice(0, 1).toUpperCase()}</span>
          </div>
        </header>

        <div className="content">
          <section className="welcome-row">
            <div>
              <p className="eyebrow">YOUR MEDIA WORKSPACE</p>
              <h1>Make room for <span>what matters.</span></h1>
              <p className="intro">Process media you own or are authorized to use. Private, temporary, and built to keep you in control.</p>
            </div>
            <div className="welcome-badge"><span>◈</span> Privacy-first processing</div>
          </section>

          <section className="download-card" id="downloader">
            <div className="card-heading">
              <div>
                <span className="step-number">01</span>
                <h2>Start with a media URL</h2>
                <p>Only HTTPS links from administrator-approved hosts can be processed.</p>
              </div>
              <span className="card-icon">↘</span>
            </div>
            <form onSubmit={submitJob} className="download-form">
              <label className="url-field">
                <span className="sr-only">HTTPS media URL</span>
                <span className="link-icon">↗</span>
                <input
                  type="url"
                  inputMode="url"
                  placeholder="https://example.com/your-authorized-media.mp4"
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  required
                />
              </label>
              <label className="format-field">
                <span>Format</span>
                <select value={format} onChange={(event) => setFormat(event.target.value)}>
                  <option value="original">Original</option>
                  <option value="mp4">MP4 video</option>
                  <option value="webm">WebM video</option>
                  <option value="mkv">MKV video</option>
                  <option value="mp3">MP3 audio</option>
                  <option value="m4a">M4A audio</option>
                  <option value="wav">WAV audio</option>
                  <option value="flac">FLAC audio</option>
                  <option value="opus">Opus audio</option>
                  <option value="subtitle_srt">Extract subtitles (SRT)</option>
                  <option value="subtitle_vtt">Extract subtitles (WebVTT)</option>
                  <option value="thumb_jpg">Thumbnail (JPEG)</option>
                  <option value="thumb_png">Thumbnail (PNG)</option>
                </select>
              </label>
              <label className="consent-row">
                <input type="checkbox" checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} />
                <span>I own this media or have permission to access and process it, and its source permits this method.</span>
              </label>
              <div className="form-footer">
                <span className="limit-label"><span>◉</span> Upload limits follow your workspace policy</span>
                <button className="button button-primary" disabled={busy || !authorized}>
                  {busy ? "Adding…" : "Add to queue"} <span>→</span>
                </button>
              </div>
              {notice && <p className="notice" role="status">{notice}</p>}
            </form>
            <div className="policy-footnote">
              <span>ⓘ</span>
              <span>YouTube is official-export-only. Other social platforms are disabled. Direct downloads require an administrator-configured host allowlist.</span>
            </div>
          </section>

          <section className="download-card upload-card" id="uploads">
            <div className="card-heading">
              <div>
                <span className="step-number">02</span>
                <h2>Upload media from your device</h2>
                <p>Files are validated by content, stored privately, and removed after processing.</p>
              </div>
              <span className="card-icon">↑</span>
            </div>
            <form onSubmit={submitUpload} className="download-form upload-form">
              <label className="file-field">
                <span>Media or subtitle file</span>
                <input
                  ref={uploadInput}
                  type="file"
                  disabled={uploadBusy}
                  accept="video/*,audio/*,.srt,.vtt"
                  onChange={(event) => {
                    const selected = event.target.files?.[0] ?? null;
                    setUploadFile(selected);
                    if (selected && /\.(srt|vtt)$/i.test(selected.name)) {
                      setUploadFormat(selected.name.toLowerCase().endsWith(".vtt") ? "vtt" : "srt");
                    } else {
                      setUploadFormat(getDefaultUploadFormat(selected));
                    }
                    setUploadNotice("");
                  }}
                  required
                />
              </label>
              <label className="format-field">
                <span>Output format</span>
                <select disabled={uploadBusy} value={uploadFormat} onChange={(event) => setUploadFormat(event.target.value)}>
                  {uploadFormats[getUploadKind(uploadFile)].map((choice) => (
                    <option key={choice.value} value={choice.value}>{choice.label}</option>
                  ))}
                </select>
              </label>
              <label className="consent-row">
                <input
                  type="checkbox"
                  checked={uploadAuthorized}
                  onChange={(event) => setUploadAuthorized(event.target.checked)}
                />
                <span>I own this media or have permission to process it.</span>
              </label>
              <div className="form-footer">
                <span className="limit-label"><span>◉</span> Configured per-file limit</span>
                <div className="upload-actions">
                  {uploadBusy && (
                    <button className="small-action" type="button" onClick={cancelUpload}>Cancel upload</button>
                  )}
                  <button className="button button-primary" disabled={uploadBusy || !uploadFile || !uploadAuthorized}>
                    {uploadBusy ? "Uploading…" : "Upload and process"} <span>→</span>
                  </button>
                </div>
              </div>
              {uploadBusy && (
                <div className="upload-progress" role="status" aria-live="polite">
                  <span>{uploadProgress === null ? "Uploading…" : `Uploading ${uploadProgress}%`}</span>
                  <progress max="100" value={uploadProgress ?? undefined} />
                </div>
              )}
              {uploadNotice && <p className="notice" role="status">{uploadNotice}</p>}
            </form>
          </section>

          <section className="stats-grid" aria-label="Account overview">
            <div className="stat-card"><span className="stat-icon mint">◷</span><div><span className="stat-label">ACTIVE JOBS</span><strong>{activeCount}</strong><small>processing now</small></div></div>
            <div className="stat-card"><span className="stat-icon violet">▤</span><div><span className="stat-label">COMPLETED</span><strong>{completedCount}</strong><small>recent jobs</small></div></div>
            <div className="stat-card"><span className="stat-icon gold">⌁</span><div><span className="stat-label">STORAGE POLICY</span><strong>Temporary</strong><small>workspace-managed expiry</small></div></div>
          </section>

          <section className="jobs-section" id="queue" aria-labelledby="queue-heading">
            <div className="section-title">
              <div><h2 id="queue-heading">Your queue</h2><p>Live status for jobs that are still processing.</p></div>
              <span className="count-pill">{activeJobs.length} active</span>
            </div>
            {jobsError && (
              <div className="notice" role="alert">
                <span>{jobsError}</span>
                <button type="button" className="small-action" onClick={() => void refreshJobs()}>Try again</button>
              </div>
            )}
            <div className="job-list" aria-live="polite" aria-relevant="additions text">
              {activeJobs.length === 0 ? (
                <div className="empty-state"><span aria-hidden="true">◌</span><strong>Your queue is clear</strong><p>Active processing jobs will appear here.</p></div>
              ) : activeJobs.map(renderJob)}
            </div>
          </section>

          <section className="jobs-section history-section" id="history" aria-labelledby="history-heading">
            <div className="section-title">
              <div><h2 id="history-heading">Recent history</h2><p>Completed, failed, and cancelled jobs from your latest activity.</p></div>
              <span className="count-pill">{historyJobs.length} recent</span>
            </div>
            <div className="job-list">
              {historyJobs.length === 0 ? (
                <div className="empty-state"><span aria-hidden="true">▤</span><strong>No history yet</strong><p>Finished jobs will appear here after processing.</p></div>
              ) : historyJobs.map(renderJob)}
            </div>
          </section>

          <footer className="footer-note"><span>◈</span> Your media is temporary and private. Never process content without permission.</footer>
        </div>
      </section>
    </main>
  );
}

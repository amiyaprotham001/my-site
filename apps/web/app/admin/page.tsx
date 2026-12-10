"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  apiRequest as request,
  type AdminHealth,
  type AdminUser,
  type AuditLog,
  type Provider,
} from "../../lib/api";

type AdminLimits = { daily: string; storageMb: string };

export default function AdminPage() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [health, setHealth] = useState<AdminHealth | null>(null);
  const [limits, setLimits] = useState<Record<string, AdminLimits>>({});
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [totpSecret, setTotpSecret] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [totpBusy, setTotpBusy] = useState(false);
  const [userSearch, setUserSearch] = useState("");
  const [debouncedUserSearch, setDebouncedUserSearch] = useState("");
  const [userOffset, setUserOffset] = useState(0);
  const [logOffset, setLogOffset] = useState(0);
  const pageSize = 50;

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedUserSearch(userSearch.trim()), 300);
    return () => window.clearTimeout(timeout);
  }, [userSearch]);

  const refresh = useCallback(async () => {
    const [healthResult, userResult, logResult, providerResult] = await Promise.all([
      request<AdminHealth>("/admin/health"),
      request<AdminUser[]>(`/admin/users?limit=${pageSize}&offset=${userOffset}&search=${encodeURIComponent(debouncedUserSearch)}`),
      request<AuditLog[]>(`/admin/audit-logs?limit=${pageSize}&offset=${logOffset}`),
      request<{ providers: Provider[] }>("/providers"),
    ]);
    setHealth(healthResult);
    setUsers(userResult);
    setLogs(logResult);
    setProviders(providerResult.providers);
    setLimits(Object.fromEntries(userResult.map((user) => [
      user.id,
      {
        daily: String(user.daily_job_limit),
        storageMb: String(Math.max(1, Math.round(user.storage_quota_bytes / 1_048_576))),
      },
    ])));
  }, [userOffset, debouncedUserSearch, logOffset]);

  useEffect(() => {
    const initial = window.setTimeout(() => {
      refresh()
        .catch((error: unknown) => setNotice(error instanceof Error ? error.message : "Could not load administration data"))
        .finally(() => setLoading(false));
    }, 0);
    return () => window.clearTimeout(initial);
  }, [refresh]);

  async function updateUser(user: AdminUser, changes: Partial<Pick<AdminUser, "suspended" | "daily_job_limit" | "storage_quota_bytes">>) {
    try {
      await request<AdminUser>(`/admin/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify(changes),
      });
      await refresh();
      setNotice("Account settings saved.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not update account");
    }
  }

  async function saveLimits(event: FormEvent<HTMLFormElement>, user: AdminUser) {
    event.preventDefault();
    const values = limits[user.id];
    if (!values) return;
    await updateUser(user, {
      daily_job_limit: Number(values.daily),
      storage_quota_bytes: Number(values.storageMb) * 1_048_576,
    });
  }

  async function beginTotpSetup() {
    setTotpBusy(true);
    setNotice("");
    try {
      const setup = await request<{ secret: string; provisioning_uri: string }>("/admin/2fa/setup", {
        method: "POST",
        body: "{}",
      });
      setTotpSecret(setup.secret);
      setNotice(`Add this secret to your authenticator: ${setup.secret}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not start two-factor setup");
    } finally {
      setTotpBusy(false);
    }
  }

  async function confirmTotp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTotpBusy(true);
    try {
      await request<void>("/admin/2fa/confirm", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      setTotpSecret("");
      setTotpCode("");
      await refresh();
      setNotice("Administrator two-factor authentication is enabled.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not confirm two-factor setup");
    } finally {
      setTotpBusy(false);
    }
  }

  async function disableTotp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTotpBusy(true);
    try {
      await request<void>("/admin/2fa/disable", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      setTotpCode("");
      await refresh();
      setNotice("Administrator two-factor authentication is disabled.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not disable two-factor authentication");
    } finally {
      setTotpBusy(false);
    }
  }

  return (
    <main className="admin-shell">
      <header className="admin-header">
        <div>
          <p className="eyebrow">OPEN MEDIA HUB</p>
          <h1>Administration</h1>
          <p className="intro">Manage accounts, quotas, provider policy, and security controls.</p>
        </div>
        <Link className="button button-primary" href="/">Back to workspace</Link>
      </header>

      {notice && <p className="notice" role="status">{notice}</p>}
      {loading ? (
        <p className="muted">Loading administration data…</p>
      ) : health ? (
        <>
          <section className="admin-summary" aria-label="System summary">
            <div className="stat-card"><div><span className="stat-label">ACTIVE JOBS</span><strong>{health.active_jobs}</strong></div></div>
            <div className="stat-card"><div><span className="stat-label">ADMIN 2FA</span><strong>{health.totp_enabled ? "Enabled" : "Not enabled"}</strong></div></div>
          </section>

          <section className="admin-card">
            <h2>Administrator two-factor authentication</h2>
            <p className="muted">Protect this administrator account with an authenticator app.</p>
            {!health.totp_enabled && !totpSecret && (
              <button className="button button-primary" disabled={totpBusy} onClick={() => void beginTotpSetup()}>
                Set up 2FA
              </button>
            )}
            {totpSecret && (
              <form className="admin-totp-form" onSubmit={confirmTotp}>
                <p className="muted">Save this setup secret securely, then enter the current six-digit authenticator code.</p>
                <code>{totpSecret}</code>
                <label>Authenticator code<input inputMode="numeric" pattern="[0-9]{6}" value={totpCode} onChange={(event) => setTotpCode(event.target.value)} required /></label>
                <button className="button button-primary" disabled={totpBusy}>Confirm 2FA</button>
              </form>
            )}
            {health.totp_enabled && (
              <form className="admin-totp-form" onSubmit={disableTotp}>
                <label>Current authenticator code<input inputMode="numeric" pattern="[0-9]{6}" value={totpCode} onChange={(event) => setTotpCode(event.target.value)} required /></label>
                <button className="small-action" disabled={totpBusy}>Disable 2FA</button>
              </form>
            )}
          </section>

          <section className="admin-card">
            <div className="section-title"><div><h2>Accounts</h2><p>Adjust per-user processing and storage quotas.</p></div><span className="count-pill">{users.length} shown</span></div>
            <div className="admin-pagination">
              <label className="admin-search">Search accounts
                <input type="search" value={userSearch} placeholder="Filter by email" onChange={(event) => { setUserSearch(event.target.value); setUserOffset(0); }} />
              </label>
              <div className="admin-page-actions">
                <button className="small-action" disabled={userOffset === 0} onClick={() => setUserOffset((value) => Math.max(0, value - pageSize))}>Previous</button>
                <span className="muted">Page {Math.floor(userOffset / pageSize) + 1}</span>
                <button className="small-action" disabled={users.length < pageSize} onClick={() => setUserOffset((value) => value + pageSize)}>Next</button>
              </div>
            </div>
            <div className="admin-list">
              {users.map((user) => (
                <article className="admin-user" key={user.id}>
                  <div className="admin-user-heading">
                    <div><strong>{user.email}</strong><span>{user.is_admin ? "Administrator" : "Member"} · {user.suspended ? "Suspended" : "Active"}</span></div>
                    <button
                      className="small-action"
                      disabled={user.is_admin}
                      onClick={() => void updateUser(user, { suspended: !user.suspended })}
                    >
                      {user.suspended ? "Restore" : "Suspend"}
                    </button>
                  </div>
                  <form className="admin-limits-form" onSubmit={(event) => void saveLimits(event, user)}>
                    <label>Daily jobs
                      <input
                        type="number"
                        min="1"
                        max="10000"
                        value={limits[user.id]?.daily ?? ""}
                        onChange={(event) => setLimits((current) => ({
                          ...current,
                          [user.id]: { ...current[user.id], daily: event.target.value },
                        }))}
                        required
                      />
                    </label>
                    <label>Storage quota (MB)
                      <input
                        type="number"
                        min="1"
                        value={limits[user.id]?.storageMb ?? ""}
                        onChange={(event) => setLimits((current) => ({
                          ...current,
                          [user.id]: { ...current[user.id], storageMb: event.target.value },
                        }))}
                        required
                      />
                    </label>
                    <button className="small-action">Save limits</button>
                  </form>
                </article>
              ))}
            </div>
          </section>

          <section className="admin-card">
            <h2>Source provider policy</h2>
            <p className="muted">These are read-only safeguards. Direct hosts are configured by the deployment administrator.</p>
            <div className="provider-list">
              {providers.map((provider) => (
                <div className="provider-row" key={provider.name}><strong>{provider.name}</strong><span>{provider.policy.replaceAll("_", " ")}</span></div>
              ))}
            </div>
          </section>

          <section className="admin-card">
            <div className="section-title"><div><h2>Recent audit events</h2><p>Latest account and administrative activity.</p></div><span className="count-pill">{logs.length} events</span></div>
            <div className="admin-page-actions">
              <button className="small-action" disabled={logOffset === 0} onClick={() => setLogOffset((value) => Math.max(0, value - pageSize))}>Previous</button>
              <span className="muted">Page {Math.floor(logOffset / pageSize) + 1}</span>
              <button className="small-action" disabled={logs.length < pageSize} onClick={() => setLogOffset((value) => value + pageSize)}>Next</button>
            </div>
            <div className="audit-list">
              {logs.map((log) => (
                <div className="audit-row" key={log.id}>
                  <strong>{log.action.replaceAll("_", " ")}</strong>
                  <span>{log.actor_id ?? "System"} · {new Date(log.created_at).toLocaleString()}</span>
                </div>
              ))}
              {logs.length === 0 && <p className="muted">No audit events have been recorded.</p>}
            </div>
          </section>
        </>
      ) : (
        <p className="muted">Administrator access is required to view this page.</p>
      )}
    </main>
  );
}

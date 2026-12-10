export default function Loading() {
  return (
    <main className="auth-page" aria-busy="true" aria-live="polite">
      <section className="auth-card auth-loading" role="status">
        <span className="brand-mark" aria-hidden="true">O</span>
        <h1>Opening your workspace…</h1>
        <p className="muted">Preparing your private media workspace.</p>
        <div className="loading-bar" aria-hidden="true"><span /></div>
      </section>
    </main>
  );
}

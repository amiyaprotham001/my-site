"use client";

import Link from "next/link";

export default function AppError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main className="auth-page">
      <section className="auth-card" role="alert">
        <span className="brand-mark" aria-hidden="true">O</span>
        <p className="eyebrow">OPEN MEDIA HUB</p>
        <h1>Something went wrong.</h1>
        <p className="muted">The page could not be displayed. Your account and media are not changed by this screen.</p>
        <div className="error-actions">
          <button className="button button-primary full" type="button" onClick={reset}>Try again</button>
          <Link className="text-button" href="/">Return to workspace</Link>
        </div>
      </section>
    </main>
  );
}

import Link from "next/link";

export default function NotFound() {
  return (
    <main className="auth-page">
      <section className="auth-card">
        <span className="brand-mark" aria-hidden="true">O</span>
        <p className="eyebrow">404 · PAGE NOT FOUND</p>
        <h1>This page isn’t here.</h1>
        <p className="muted">The link may be outdated, or the page may have moved. Your workspace is still available.</p>
        <Link className="button button-primary full" href="/">Back to workspace</Link>
      </section>
    </main>
  );
}

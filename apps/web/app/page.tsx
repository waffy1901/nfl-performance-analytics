import Link from "next/link";
import Dashboard from "./dashboard";

export default function HomePage() {
  return (
    <>
      <a className="skip-link" href="#comparison">Skip to team comparison</a>
      <header className="masthead">
        <div className="shell masthead-inner">
          <div>
            <h1>NFL Performance Analytics</h1>
            <p>Compare regular-season records, scoring margins, and trends across the league.</p>
          </div>
          <nav className="masthead-nav" aria-label="Dashboard">
            <a className="masthead-link" href="#comparison">
              Compare teams <span aria-hidden="true">↓</span>
            </a>
            <Link className="masthead-link" href="/advanced/" prefetch={false}>
              Advanced stats
            </Link>
            <Link className="masthead-link" href="/history/" prefetch={false}>
              Historical stats
            </Link>
          </nav>
        </div>
      </header>
      <main className="shell dashboard-page">
        <Dashboard />
      </main>
    </>
  );
}

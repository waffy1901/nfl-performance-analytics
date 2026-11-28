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
          <a className="masthead-link" href="#comparison">
            Compare teams <span aria-hidden="true">↓</span>
          </a>
        </div>
      </header>
      <main className="shell dashboard-page">
        <Dashboard />
      </main>
    </>
  );
}

import type { Metadata } from "next";
import Link from "next/link";
import HistoryDashboard from "../history/history-dashboard";
import "./advanced.css";

export const metadata: Metadata = {
  title: "Advanced stats | NFL Performance Analytics",
  description: "Compare offensive and defensive EPA, success rates and player efficiency across completed NFL seasons.",
};

export default function AdvancedPage() {
  return (
    <>
      <a className="skip-link" href="#advanced">Skip to advanced stats</a>
      <header className="masthead advanced-header">
        <div className="shell masthead-inner">
          <div>
            <h1>Advanced NFL stats</h1>
            <p>Compare offenses, defenses and individual players across completed regular seasons.</p>
          </div>
          <nav className="masthead-nav" aria-label="Dashboard">
            <Link className="masthead-link" href="/" prefetch={false}>Latest results</Link>
            <Link className="masthead-link" href="/history/" prefetch={false}>Historical stats</Link>
          </nav>
        </div>
      </header>
      <main id="advanced" className="shell dashboard-page" tabIndex={-1}>
        <HistoryDashboard advanced />
      </main>
    </>
  );
}

import type { Metadata } from "next";
import Link from "next/link";
import HistoryDashboard from "./history-dashboard";

export const metadata: Metadata = {
  title: "Historical stats | NFL Performance Analytics",
  description: "Compare franchise records and offensive efficiency across completed NFL seasons.",
};

export default function HistoryPage() {
  return (
    <>
      <a className="skip-link" href="#history">Skip to historical stats</a>
      <header className="masthead">
        <div className="shell masthead-inner">
          <div>
            <h1>Historical NFL stats</h1>
            <p>Compare franchise records, weekly offense, and league leaders across completed regular seasons.</p>
          </div>
          <Link className="masthead-link" href="/" prefetch={false}>Latest results</Link>
        </div>
      </header>
      <main id="history" className="shell dashboard-page" tabIndex={-1}>
        <HistoryDashboard />
      </main>
    </>
  );
}

"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

import {
  readSnapshot,
  seasonIsDelayed,
  SNAPSHOT_PATH,
  type Snapshot,
  type SnapshotSeason,
  type SnapshotTeam,
} from "../lib/snapshot";
import featuredTeams from "./featured-teams.json";
import ScoringTrends from "./scoring-trends";

type LoadState =
  | { status: "loading" }
  | { status: "unavailable" }
  | { status: "ready"; snapshot: Snapshot };

const MAX_TIMEOUT_MS = 2_147_483_647;

const dateFormatter = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeZone: "UTC",
});
const timestampFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "America/New_York",
  timeZoneName: "short",
});
const integerFormatter = new Intl.NumberFormat("en-US");
const percentageFormatter = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 1,
});

function SeasonDate({ date }: { date: string }) {
  return <time dateTime={date}>{dateFormatter.format(new Date(date))}</time>;
}

function Timestamp({ timestamp }: { timestamp: string }) {
  return <time dateTime={timestamp}>{timestampFormatter.format(new Date(timestamp))}</time>;
}

function Metric({ label, value }: { label: string; value: string | null }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        {value ?? (
          <>
            <span aria-hidden="true">—</span>
            <span className="visually-hidden">Unavailable</span>
          </>
        )}
      </dd>
    </div>
  );
}

function TeamCard({
  team,
  series,
  tied,
}: {
  team: SnapshotTeam;
  series: "first" | "second";
  tied: boolean;
}) {
  const rank = team.league_rank === null
    ? null
    : `${tied ? "Tied " : ""}#${team.league_rank}`;
  const margin = team.point_differential === null
    ? null
    : `${team.point_differential > 0 ? "+" : ""}${integerFormatter.format(team.point_differential)}`;

  return (
    <article className={`team-card series-${series}`} data-team={team.franchise_id}>
      <header className="team-card-header">
        <h3>{team.team_name}</h3>
        <span className="team-code">{team.franchise_id}</span>
      </header>

      <div className="team-record">
        <div>
          <p className="record-number">
            <span aria-hidden="true">{team.wins}–{team.losses}–{team.ties}</span>
            <span className="visually-hidden">{team.wins} wins, {team.losses} losses, {team.ties} ties</span>
          </p>
          <p className="record-label">Wins–losses–ties</p>
        </div>
        <p className="game-coverage">
          {team.games_played} of {team.games_listed} games final
        </p>
      </div>

      <dl className="team-metrics">
        <Metric label="Points scored" value={team.points_for === null ? null : integerFormatter.format(team.points_for)} />
        <Metric label="Points allowed" value={team.points_against === null ? null : integerFormatter.format(team.points_against)} />
        <Metric label="Point differential" value={margin} />
        <Metric label="Win percentage" value={team.win_percentage === null ? null : percentageFormatter.format(team.win_percentage)} />
        <Metric label="League rank" value={rank} />
      </dl>
    </article>
  );
}

function TeamSelect({
  id,
  label,
  teams,
  selected,
  onSelect,
}: {
  id: string;
  label: string;
  teams: SnapshotTeam[];
  selected: string;
  onSelect: (franchiseId: string) => void;
}) {
  return (
    <div className="filter">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={selected} onChange={(event) => onSelect(event.target.value)}>
        {teams.map(({ franchise_id, team_name }) => (
          <option key={franchise_id} value={franchise_id}>{team_name}</option>
        ))}
      </select>
    </div>
  );
}

function ResultCoverage({ season }: { season: SnapshotSeason }) {
  const { stale_after } = season;
  const subscribe = useCallback((onChange: () => void) => {
    if (stale_after === null) {
      return () => {};
    }

    const deadline = Date.parse(stale_after);
    let timeout: number | undefined;

    function checkDeadline() {
      window.clearTimeout(timeout);
      // The warning starts one millisecond after the deadline.
      const remaining = deadline - Date.now() + 1;
      if (remaining > 0) {
        timeout = window.setTimeout(checkDeadline, Math.min(remaining, MAX_TIMEOUT_MS));
      }
      onChange();
    }

    checkDeadline();
    document.addEventListener("visibilitychange", checkDeadline);
    return () => {
      window.clearTimeout(timeout);
      document.removeEventListener("visibilitychange", checkDeadline);
    };
  }, [stale_after]);

  const delayed = useSyncExternalStore(subscribe, () => seasonIsDelayed(season, Date.now()));
  return (
    <p className={`coverage${delayed ? " coverage-delayed" : ""}`} role="status">
      {delayed && <strong>Results may be delayed. </strong>}
      {season.last_final_date
        ? <>Latest included final <SeasonDate date={season.last_final_date} />.</>
        : "No final results are available for this season."}
    </p>
  );
}

function DataSource({ snapshot, season }: { snapshot: Snapshot; season: SnapshotSeason }) {
  const { source } = snapshot;
  return (
    <section className="data-source" id="data-source" aria-labelledby="data-source-title">
      <div>
        <h2 id="data-source-title">Data source</h2>
        <p>
          Schedules and results from <a href={source.url}>{source.attribution}</a> under{" "}
          <a href={source.license_url}>{source.license}</a>. Data is normalized to franchise IDs
          and summarized from final regular-season scores.
        </p>
      </div>
      <dl>
        <div>
          <dt>Source retrieved</dt>
          <dd><Timestamp timestamp={season.retrieved_at} /></dd>
        </div>
        <div>
          <dt>Snapshot generated</dt>
          <dd><Timestamp timestamp={snapshot.generated_at} /></dd>
        </div>
        <div>
          <dt>Source revision</dt>
          <dd><code title={season.source_revision}>{season.source_revision.slice(0, 12)}</code></dd>
        </div>
      </dl>
    </section>
  );
}

function Comparison({ snapshot }: { snapshot: Snapshot }) {
  const [selectedSeason, setSelectedSeason] = useState<number | null>(null);
  const [[firstId, secondId], setTeamIds] = useState(() => featuredTeams.map(({ id }) => id));

  const seasons = snapshot.seasons.toSorted((a, b) => b.season - a.season);
  const season = seasons.find((item) => item.season === selectedSeason) ?? seasons[0];
  const teams = season.teams.toSorted((a, b) => a.team_name.localeCompare(b.team_name, "en-US"));
  const first = teams.find((team) => team.franchise_id === firstId)
    ?? teams.find((team) => team.franchise_id === featuredTeams[0].id)
    ?? teams[0];
  const remaining = teams.filter((team) => team !== first);
  const second = remaining.find((team) => team.franchise_id === secondId)
    ?? remaining.find((team) => team.franchise_id === featuredTeams[1].id)
    ?? remaining[0];
  const rankCounts = new Map<number, number>();
  for (const team of teams) {
    if (team.league_rank !== null) {
      rankCounts.set(team.league_rank, (rankCounts.get(team.league_rank) ?? 0) + 1);
    }
  }

  return (
    <>
      <section id="comparison" aria-labelledby="comparison-title" tabIndex={-1}>
        <div className="comparison-heading">
          <h2 id="comparison-title">Team comparison</h2>
          <ResultCoverage season={season} />
        </div>

        <div className="filters">
          <div className="filter">
            <label htmlFor="season">Season</label>
            <select
              id="season"
              value={season.season}
              onChange={(event) => setSelectedSeason(Number(event.target.value))}
            >
              {seasons.map((item) => <option key={item.season} value={item.season}>{item.season}</option>)}
            </select>
          </div>
          <TeamSelect
            id="first-team"
            label="First team"
            teams={teams}
            selected={first.franchise_id}
            onSelect={(id) => setTeamIds([id, id === second.franchise_id ? first.franchise_id : second.franchise_id])}
          />
          <TeamSelect
            id="second-team"
            label="Second team"
            teams={teams}
            selected={second.franchise_id}
            onSelect={(id) => setTeamIds([id === first.franchise_id ? second.franchise_id : first.franchise_id, id])}
          />
        </div>

        <div className="team-grid">
          <TeamCard team={first} series="first" tied={first.league_rank !== null && (rankCounts.get(first.league_rank) ?? 0) > 1} />
          <TeamCard team={second} series="second" tied={second.league_rank !== null && (rankCounts.get(second.league_rank) ?? 0) > 1} />
        </div>
        <p className="comparison-note">
          League rank uses win percentage. A tie counts as half a win.{" "}
          <a href={`/advanced/?season=${season.season}&first=${first.franchise_id}&second=${second.franchise_id}`}>
            Compare {first.franchise_id} and {second.franchise_id} in advanced stats
          </a>
        </p>
      </section>
      <ScoringTrends teams={[first, second]} />
      <DataSource snapshot={snapshot} season={season} />
    </>
  );
}

export default function Dashboard() {
  const [load, setLoad] = useState<LoadState>({ status: "loading" });
  const [request, setRequest] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15_000);
    let active = true;

    async function loadSnapshot() {
      try {
        const response = await fetch(SNAPSHOT_PATH, {
          cache: "no-cache",
          mode: "same-origin",
          signal: controller.signal,
        });
        if (!response.ok) {
          throw new Error(`Snapshot returned HTTP ${response.status}`);
        }
        const snapshot = readSnapshot(await response.json());
        if (active) {
          setLoad({ status: "ready", snapshot });
        }
      } catch {
        if (active) {
          setLoad({ status: "unavailable" });
        }
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void loadSnapshot();
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [request]);

  if (load.status === "ready") {
    return <Comparison snapshot={load.snapshot} />;
  }

  return (
    <section id="comparison" aria-labelledby="comparison-title" tabIndex={-1}>
      <div className="comparison-heading">
        <h2 id="comparison-title">Team comparison</h2>
        <div className="load-state">
          <p role="status">
            {load.status === "loading" ? "Loading season results…" : "Season results are unavailable."}
          </p>
          {load.status === "unavailable" && (
            <button
              className="retry"
              type="button"
              onClick={() => {
                setLoad({ status: "loading" });
                setRequest((attempt) => attempt + 1);
              }}
            >
              Try again
            </button>
          )}
        </div>
      </div>
      <ul className="team-grid" role="list">
        {featuredTeams.map(({ id, name }, index) => (
          <li key={id} data-team={id} className={`team-card series-${index === 0 ? "first" : "second"} team-preview`}>
            <strong>{name}</strong>
            <span className="team-code">{id}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

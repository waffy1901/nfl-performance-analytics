"use client";

import { useEffect, useState, type ReactNode } from "react";
import {
  HISTORY_PATH, historySeasonPath, leaderboardMetrics, passingReplayPath,
  readHistoryIndex, readHistorySeason, readPassingReplay,
  type HistoryEntry, type HistoryIndex, type HistorySeason, type HistoryTeam, type Leader,
  type LeaderboardMetric, type Offense, type PassingReplay, type TeamRecord,
} from "../../lib/history";
import featuredTeams from "../featured-teams.json";
import AdvancedStats from "../advanced/advanced-stats";

type Load<T> = { status: "loading" | "unavailable" } | { status: "ready"; data: T };
const integer = new Intl.NumberFormat("en-US");
const percentage = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const epa = new Intl.NumberFormat("en-US", { minimumFractionDigits: 3, maximumFractionDigits: 3, signDisplay: "exceptZero" });

function useArchiveFile<T>(path: string, read: (value: unknown) => T) {
  const [load, setLoad] = useState<Load<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15_000);
    let active = true;
    async function fetchArchive() {
      try {
        const response = await fetch(path, {
          mode: "same-origin",
          cache: path === HISTORY_PATH ? "no-cache" : "default",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = read(await response.json());
        if (active) setLoad({ status: "ready", data });
      } catch {
        if (active) setLoad({ status: "unavailable" });
      } finally {
        window.clearTimeout(timeout);
      }
    }
    void fetchArchive();
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [path, read, attempt]);

  return {
    load,
    retry: () => {
      setLoad({ status: "loading" });
      setAttempt((value) => value + 1);
    },
  };
}

function LoadMessage({ state, label, retry }: { state: "loading" | "unavailable"; label: string; retry: () => void }) {
  return (
    <div className="load-state">
      <p role="status">{state === "loading" ? `Loading ${label}…` : `Could not load ${label}.`}</p>
      {state === "unavailable" && <button className="retry" type="button" onClick={retry}>Try again</button>}
    </div>
  );
}

function Table({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="score-table history-table" role="region" aria-label={label} tabIndex={0}>
      <table>
        <caption className="visually-hidden">{label}</caption>
        {children}
      </table>
    </div>
  );
}

function RecordCell({ team, heading }: { team: TeamRecord | undefined; heading: string }) {
  if (!team) return "Unavailable";
  return (
    <>
      {team.team_name !== heading && <span className="history-scores">{team.team_name}</span>}
      <strong aria-hidden="true">{team.wins}–{team.losses}–{team.ties}</strong>
      <span className="visually-hidden">{team.wins} wins, {team.losses} losses, {team.ties} ties</span>
      <span className="history-scores">{team.points_for} scored · {team.points_against} allowed</span>
    </>
  );
}

function TeamHistories({ index, first, second }: { index: HistoryIndex; first: TeamRecord; second: TeamRecord }) {
  return (
    <Table label="Franchise records by season">
      <thead>
        <tr><th scope="col">Season</th><th scope="col">{first.team_name}</th><th scope="col">{second.team_name}</th></tr>
      </thead>
      <tbody>
        {index.seasons.map(({ season, teams }) => (
          <tr key={season}>
            <th scope="row">{season}</th>
            <td><RecordCell team={teams.find((team) => team.franchise_id === first.franchise_id)} heading={first.team_name} /></td>
            <td><RecordCell team={teams.find((team) => team.franchise_id === second.franchise_id)} heading={second.team_name} /></td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function format(value: number | null, formatter = integer) {
  return value === null ? "Unavailable" : formatter.format(value);
}

function PlayCoverage({ offense }: { offense: Offense }) {
  const { rated_plays: rated, eligible_plays: eligible } = offense;
  return <>{integer.format(rated)} of {integer.format(eligible)}</>;
}

function WeeklyOffense({ team, series }: { team: HistoryTeam; series: "first" | "second" }) {
  return (
    <article className={`team-card series-${series}`}>
      <header className="team-card-header"><h3>{team.team_name}</h3></header>
      <dl className="team-metrics">
        <div><dt>Passing yards</dt><dd>{format(team.passing_yards)}</dd></div>
        <div><dt>Rushing yards</dt><dd>{format(team.rushing_yards)}</dd></div>
        <div><dt>EPA per play</dt><dd>{format(team.epa_per_play, epa)}</dd></div>
        <div><dt>Success rate</dt><dd>{format(team.success_rate, percentage)}</dd></div>
        <div><dt>Rated plays</dt><dd><PlayCoverage offense={team} /></dd></div>
      </dl>
      <details className="history-weeks">
        <summary>Week-by-week offense</summary>
        <Table label={`${team.team_name} weekly offense`}>
          <thead>
            <tr>
              <th scope="col">Week</th><th scope="col">Opponent</th><th scope="col">Passing yards</th>
              <th scope="col">Rushing yards</th><th scope="col">EPA per play</th>
              <th scope="col">Success</th><th scope="col">Rated plays</th>
            </tr>
          </thead>
          <tbody>
            {team.weeks.map((week) => (
              <tr key={week.week}>
                <th scope="row">{week.week}</th><td>{week.opponent_franchise_id}</td>
                <td>{format(week.passing_yards)}</td><td>{format(week.rushing_yards)}</td>
                <td>{format(week.epa_per_play, epa)}</td><td>{format(week.success_rate, percentage)}</td>
                <td><PlayCoverage offense={week} /></td>
              </tr>
            ))}
          </tbody>
        </Table>
      </details>
    </article>
  );
}

function PlayerLeaderboard({ label, leaders, yardageScale }: {
  label: string;
  leaders: Leader[];
  yardageScale?: number;
}) {
  if (!leaders.length) return <p role="status">No complete statistics are available for these leaders.</p>;
  return (
    <Table label={label}>
      <thead><tr><th scope="col">Rank</th><th scope="col">Player</th><th scope="col">Teams</th><th scope="col">Yards</th></tr></thead>
      <tbody>
        {leaders.map((player, position) => (
          <tr key={player.player_id}>
            <td>{position + 1}</td><th scope="row">{player.player_name}</th>
            <td>{player.franchise_ids.join(", ")}</td>
            <td>
              {integer.format(player.yards)}
              {yardageScale !== undefined && (
                <span className="replay-yardage" aria-hidden="true">
                  <span style={{ transform: `scaleX(${Math.max(0, player.yards) / yardageScale})` }} />
                </span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function ReplayPlayback({ replay }: { replay: PassingReplay }) {
  const [week, setWeek] = useState(1);
  const [playing, setPlaying] = useState(false);
  const lastWeek = replay.weeks.length;
  const frame = replay.weeks[week - 1];
  const yardageScale = Math.max(1, ...replay.weeks.flatMap(({ leaders }) => leaders.map(({ yards }) => yards)));

  useEffect(() => {
    if (!playing || week === lastWeek) return;
    const timer = window.setTimeout(() => {
      setWeek(week + 1);
      if (week + 1 === lastWeek) setPlaying(false);
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [playing, week, lastWeek]);

  return (
    <>
      <div className="replay-controls">
        <button className="retry" type="button" onClick={() => {
          if (!playing && week === lastWeek) setWeek(1);
          setPlaying(!playing);
        }}>
          {playing ? "Pause" : "Play"}
        </button>
        <div className="replay-week">
          <label htmlFor="replay-week" className="visually-hidden">Replay week</label>
          <span aria-hidden="true">Week {week} of {lastWeek}</span>
          <input id="replay-week" type="range" min={1} max={lastWeek} value={week}
            aria-valuetext={`Week ${week} of ${lastWeek}`} onChange={(event) => {
              setPlaying(false);
              setWeek(Number(event.currentTarget.value));
            }} />
        </div>
      </div>
      <PlayerLeaderboard
        label={`${replay.season} passing yards through Week ${week}`}
        leaders={frame.leaders}
        yardageScale={yardageScale}
      />
    </>
  );
}

function ReplayFile({ season, checksum }: { season: HistorySeason; checksum: string }) {
  const [read] = useState(() => (value: unknown) => readPassingReplay(value, season));
  const { load, retry } = useArchiveFile(passingReplayPath(season.season, checksum), read);
  return load.status === "ready"
    ? <ReplayPlayback replay={load.data} />
    : <LoadMessage state={load.status} label={`${season.season} passing replay`} retry={retry} />;
}

function PassingLeaderboardReplay({ season, checksum }: { season: HistorySeason; checksum: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="history-replay" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Passing yards replay</summary>
      {open && <ReplayFile season={season} checksum={checksum} />}
    </details>
  );
}

function SeasonDetails({ entry, first, second, advanced }: {
  entry: HistoryEntry;
  first: TeamRecord;
  second: TeamRecord;
  advanced: boolean;
}) {
  const [metric, setMetric] = useState<LeaderboardMetric>("passing_yards");
  const seasonNumber = entry.season;
  const [read] = useState(() => (value: unknown) => readHistorySeason(value, seasonNumber));
  const { load, retry } = useArchiveFile(historySeasonPath(entry), read);
  if (load.status !== "ready") {
    return <section aria-label="Season details"><LoadMessage state={load.status} label={`${entry.season} statistics`} retry={retry} /></section>;
  }
  const season = load.data;
  const firstTeam = season.teams.find((team) => team.franchise_id === first.franchise_id);
  const secondTeam = season.teams.find((team) => team.franchise_id === second.franchise_id);
  if (!firstTeam || !secondTeam) return <p role="status">Team statistics are unavailable.</p>;
  if (advanced) return <AdvancedStats season={season} selected={[firstTeam, secondTeam]} />;

  return (
    <>
      <section aria-labelledby="offense-title">
        <h2 id="offense-title">{entry.season} offense</h2>
        <p className="history-help">EPA measures the change in expected points. Success rate is the share of rated pass and run plays with positive EPA.</p>
        <div className="team-grid">
          <WeeklyOffense team={firstTeam} series="first" />
          <WeeklyOffense team={secondTeam} series="second" />
        </div>
      </section>
      <section aria-labelledby="leaders-title">
        <div className="comparison-heading">
          <h2 id="leaders-title">{entry.season} player leaders</h2>
          <div className="filter">
            <label htmlFor="history-metric">Leaderboard</label>
            <select id="history-metric" value={metric} onChange={(event) => setMetric(event.target.value as LeaderboardMetric)}>
              {Object.entries(leaderboardMetrics).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </div>
        </div>
        {metric === "passing_yards" && entry.passing_replay_sha256 && (
          <PassingLeaderboardReplay season={season} checksum={entry.passing_replay_sha256} />
        )}
        <PlayerLeaderboard label={`${entry.season} ${leaderboardMetrics[metric]} leaders`} leaders={season.leaderboards[metric]} />
      </section>
    </>
  );
}

function HistoryExplorer({ index, advanced }: { index: HistoryIndex; advanced: boolean }) {
  // This explorer mounts after the client has fetched the index. Resolve deep
  // links against the actual seasons and franchises in that archive.
  const [query] = useState(() => new URLSearchParams(window.location.search));
  const [season, setSeason] = useState(Number(query.get("season")) || index.seasons[0].season);
  const [teamIds, setTeamIds] = useState(() => [
    query.get("first") ?? featuredTeams[0].id,
    query.get("second") ?? featuredTeams[1].id,
  ]);
  const entry = index.seasons.find((item) => item.season === season) ?? index.seasons[0];
  const teams = entry.teams.toSorted((a, b) => a.team_name.localeCompare(b.team_name, "en-US"));
  const first = teams.find((team) => team.franchise_id === teamIds[0]) ?? teams[0];
  const others = teams.filter((team) => team !== first);
  const second = others.find((team) => team.franchise_id === teamIds[1]) ?? others[0];

  return (
    <>
      <section aria-labelledby="histories-title">
        <div className="comparison-heading">
          <h2 id="histories-title">{advanced ? "Team efficiency" : "Franchise comparison"}</h2>
          {advanced ? <a href="#players">Player efficiency ↓</a> : (
            <a href={`/advanced/?season=${entry.season}&first=${first.franchise_id}&second=${second.franchise_id}`}>
              Advanced stats for {entry.season} →
            </a>
          )}
        </div>
        {season !== entry.season && (
          <p className="history-help">The archive does not include {season}. Showing the latest completed season, {entry.season}.</p>
        )}
        <div className="filters">
          <div className="filter">
            <label htmlFor="history-season">{advanced ? "Season" : "Detail season"}</label>
            <select id="history-season" value={entry.season} onChange={(event) => setSeason(Number(event.target.value))}>
              {index.seasons.map((item) => <option key={item.season}>{item.season}</option>)}
            </select>
          </div>
          {[first, second].map((team, position) => (
            <div className="filter" key={position}>
              <label htmlFor={`history-team-${position}`}>{position === 0 ? "First team" : "Second team"}</label>
              <select id={`history-team-${position}`} value={team.franchise_id} onChange={(event) => {
                const other = position === 0 ? second : first;
                const id = event.target.value;
                const otherId = id === other.franchise_id ? team.franchise_id : other.franchise_id;
                setTeamIds(position === 0 ? [id, otherId] : [otherId, id]);
              }}>
                {teams.map((item) => <option key={item.franchise_id} value={item.franchise_id}>{item.team_name}</option>)}
              </select>
            </div>
          ))}
        </div>
        {!advanced && <TeamHistories index={index} first={first} second={second} />}
      </section>
      <SeasonDetails key={entry.sha256} entry={entry} first={first} second={second} advanced={advanced} />
      <section className="data-source" aria-labelledby="history-source">
        <div>
          <h2 id="history-source">Data sources</h2>
          <p>
            <a href="https://github.com/nflverse/nflverse-data/releases/tag/schedules">Schedules and results</a> by nflverse and Lee Sharpe’s nfldata.
            {" "}<a href="https://github.com/nflverse/nflverse-data">Player, team, and play-by-play data</a> by nflverse and nflfastR.
            Adapted under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.
          </p>
        </div>
      </section>
    </>
  );
}

export default function HistoryDashboard({ advanced = false }: { advanced?: boolean }) {
  const { load, retry } = useArchiveFile(HISTORY_PATH, readHistoryIndex);
  return load.status === "ready"
    ? <HistoryExplorer index={load.data} advanced={advanced} />
    : <LoadMessage state={load.status} label="historical seasons" retry={retry} />;
}

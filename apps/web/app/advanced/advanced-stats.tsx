import { useRef, useState } from "react";
import { efficiency, netEpa, playerEfficiency, rankBy, teamRankings, type Unit } from "../../lib/efficiency";
import type { HistorySeason, HistoryTeam, LeaderboardMetric } from "../../lib/history";
import EfficiencyPlot from "./efficiency-plot";
import { epa, percent, playCount } from "./format";

type Selection = [HistoryTeam, HistoryTeam];
type Rankings = ReturnType<typeof teamRankings>;
const units = { offense: "Offense", defense: "Defense" };
const categories = { passing_yards: "Passing", rushing_yards: "Rushing", receiving_yards: "Receiving" };
const volume = { passing_yards: "Attempts", rushing_yards: "Carries", receiving_yards: "Receptions" };
const rates = { passing_yards: "Yards/attempt", rushing_yards: "Yards/carry", receiving_yards: "Yards/reception" };
const shortVolume = { passing_yards: "att", rushing_yards: "car", receiving_yards: "rec" };

function Toggle<T extends string>({ name, choices, value, onChange }: {
  name: string;
  choices: Record<T, string>;
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="measure-toggle">
      <legend className="visually-hidden">{name}</legend>
      {(Object.keys(choices) as T[]).map((key) => (
        <label key={key}>
          <input className="visually-hidden" type="radio" name={name} checked={value === key} onChange={() => onChange(key)} />
          <span>{choices[key]}</span>
        </label>
      ))}
    </fieldset>
  );
}

function RankedValue({ team, rows, format }: {
  team: HistoryTeam;
  rows: Rankings["net"];
  format: (value: number) => string;
}) {
  const row = rows.find((row) => row.item === team);
  if (!row || row.value === null) return <span className="stat-missing">Unavailable</span>;
  return (
    <span className="ranked-value">
      {format(row.value)}
      <span className="rank-tag"><span className="visually-hidden">League rank </span>#{row.rank}</span>
    </span>
  );
}

function TeamEfficiency({ team, rankings, series }: {
  team: HistoryTeam;
  rankings: Rankings;
  series: string;
}) {
  return (
    <article className={`team-card efficiency-card series-${series}`}>
      <header className="team-card-header">
        <h3>{team.team_name}</h3>
        <span className="team-code">{team.franchise_id}</span>
      </header>
      <div className="net-epa">
        Net EPA/play
        <RankedValue team={team} rows={rankings.net} format={epa} />
      </div>
      <table>
        <caption className="visually-hidden">{team.team_name} efficiency and league ranks</caption>
        <thead>
          <tr><th scope="col">Unit</th><th scope="col">EPA/play</th><th scope="col">Success rate</th></tr>
        </thead>
        <tbody>
          {(["offense", "defense"] as const).map((unit) => (
            <tr key={unit}>
              <th scope="row">{units[unit]}</th>
              <td><RankedValue team={team} rows={rankings[unit].epa} format={epa} /></td>
              <td><RankedValue team={team} rows={rankings[unit].success} format={percent} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </article>
  );
}

function LeagueRankings({ teams, selected, rankings, season }: {
  teams: HistoryTeam[];
  selected: Selection;
  rankings: Rankings;
  season: number;
}) {
  const [unit, setUnit] = useState<Unit>("offense");
  const [sort, setSort] = useState<"epa" | "success" | "net">("epa");
  const table = useRef<HTMLDivElement>(null);
  const rows = sort === "net" ? rankings.net : rankings[unit][sort];
  const allowed = unit === "defense";
  const labels = { epa: "EPA/play", success: "Success", net: "Net EPA/play" };
  const direction = allowed && sort !== "net" ? "ascending" : "descending";
  const label = `${season} ${unit} league rankings`;
  return (
    <section className="trends league-panel" aria-labelledby="league-title">
      <div className="trends-heading">
        <h2 id="league-title">{season} league rankings</h2>
        {teams[0].defense && (
          <Toggle<Unit> name="Team unit" choices={units} value={unit} onChange={(value) => {
            setUnit(value);
            table.current?.scrollTo(0, 0);
          }} />
        )}
      </div>
      <p className="history-help">
        {allowed
          ? "Defense shows opponents’ EPA and success rate. Lower values are better."
          : "Higher EPA per play and success rate are better for offenses."}
        {" "}Select a column to rank the league. Ties share a rank.
      </p>
      <div className="league-layout">
        <EfficiencyPlot key={selected[0].franchise_id} teams={teams} selected={selected} unit={unit} />
        <div className="score-table ranking-table" ref={table} role="region" aria-label={label} tabIndex={0}>
          <table>
            <caption className="visually-hidden">{label}</caption>
            <thead>
              <tr>
                <th scope="col">Rank</th><th scope="col">Team</th>
                {(["epa", "success", "net"] as const).map((key) => (
                  <th key={key} scope="col" aria-sort={sort === key ? direction : undefined}>
                    <button type="button" onClick={() => {
                      setSort(key);
                      table.current?.scrollTo({ top: 0 });
                    }}>
                      {labels[key]}{allowed && key !== "net" && <span className="visually-hidden"> allowed</span>}
                      <span aria-hidden="true">{sort === key ? (direction === "ascending" ? "↑" : "↓") : "↕"}</span>
                    </button>
                  </th>
                ))}
                <th scope="col">Rated / eligible</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ item: team, rank }) => {
                const stats = efficiency(team, unit);
                const net = netEpa(team);
                const series = team === selected[0] ? "first" : team === selected[1] ? "second" : null;
                return (
                  <tr key={team.franchise_id} className={series ? `series-${series}` : undefined}>
                    <td>{rank ?? "—"}</td>
                    <th scope="row">
                      <span className={series ? "series-label" : undefined} title={team.team_name}>{team.franchise_id}</span>
                      <span className="visually-hidden"> {team.team_name}</span>
                    </th>
                    <td>{stats?.epa_per_play == null ? "Unavailable" : epa(stats.epa_per_play)}</td>
                    <td>{stats?.success_rate == null ? "Unavailable" : percent(stats.success_rate)}</td>
                    <td>{net === null ? "Unavailable" : epa(net)}</td>
                    <td>{stats ? playCount(stats) : "Unavailable"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

function PlayerRankings({ season }: { season: HistorySeason }) {
  const [metric, setMetric] = useState<LeaderboardMetric>("passing_yards");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<"rate" | "aboveAverage">("rate");
  const table = useRef<HTMLDivElement>(null);
  const board = season.player_efficiency?.[metric];
  if (!board) {
    return <section id="players"><h2>Player efficiency</h2><p>Player efficiency is unavailable for this season.</p></section>;
  }
  const { average, players } = playerEfficiency(board);
  const query = search.trim().toUpperCase();
  const isTeam = season.teams.some(({ franchise_id }) => franchise_id === query);
  const rows = rankBy(players, (player) => player[sort]).filter(({ item }) =>
    isTeam ? item.franchise_ids.includes(query) : item.player_name.toUpperCase().includes(query)
  );
  const label = `${season.season} ${categories[metric].toLowerCase()} efficiency`;
  return (
    <section id="players" className="trends" aria-labelledby="players-title">
      <div className="trends-heading">
        <h2 id="players-title">{season.season} player efficiency</h2>
        <Toggle<LeaderboardMetric> name="Player category" choices={categories} value={metric} onChange={(value) => {
          setMetric(value);
          table.current?.scrollTo(0, 0);
        }} />
      </div>
      <div className="player-tools">
        <div>
          <strong>{players.length} players · {board.minimum}+ {volume[metric].toLowerCase()}</strong>
          {average !== null && <span>Qualifying average · {average.toFixed(2)} {rates[metric].toLowerCase()}</span>}
        </div>
        <label>
          <span className="visually-hidden">Find a player or team code</span>
          <input type="search" placeholder="Player or team code" value={search} onChange={(e) => {
            setSearch(e.target.value);
            table.current?.scrollTo(0, 0);
          }} />
        </label>
      </div>
      <p className="comparison-note">
        Yards above average shows how many more or fewer yards a player gained than the group average
        on the same number of {volume[metric].toLowerCase()}. Filtering keeps league ranks and full-season totals.
      </p>
      {rows.length ? (
        <div className="score-table ranking-table" ref={table} role="region" aria-label={label} tabIndex={0}>
          <table>
            <caption className="visually-hidden">{label}</caption>
            <thead>
              <tr>
                <th scope="col" aria-label="Rank"><span className="wide-stat">Rank</span><span className="compact-stat">#</span></th>
                <th scope="col">Player</th>
                {(["rate", "aboveAverage"] as const).map((key) => (
                  <th key={key} scope="col" aria-sort={sort === key ? "descending" : undefined}>
                    <button type="button" aria-label={key === "rate" ? rates[metric] : "Yards above average"} onClick={() => {
                      setSort(key);
                      table.current?.scrollTo({ top: 0 });
                    }}>
                      <span className="wide-stat">{key === "rate" ? rates[metric] : "Yards above average"}</span>
                      <span className="compact-stat">{key === "rate" ? `Yds/${shortVolume[metric]}` : "Vs avg"}</span>
                      <span aria-hidden="true">{sort === key ? "↓" : "↕"}</span>
                    </button>
                  </th>
                ))}
                <th className="wide-stat" scope="col">{volume[metric]}</th><th className="wide-stat" scope="col">Yards</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ item: player, rank }) => (
                <tr key={player.player_id}>
                  <td>{rank}</td>
                  <th scope="row">{player.player_name} <span className="player-team">{player.franchise_ids.join(", ")}</span></th>
                  <td>
                    {player.rate.toFixed(2)}
                    <span className="compact-stat">{player.opportunities} {shortVolume[metric]}</span>
                  </td>
                  <td>
                    {player.aboveAverage.toLocaleString("en-US", { signDisplay: "exceptZero", maximumFractionDigits: 1 })}
                    <span className="compact-stat">{player.yards.toLocaleString("en-US")} yds</span>
                  </td>
                  <td className="wide-stat">{player.opportunities}</td><td className="wide-stat">{player.yards.toLocaleString("en-US")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p role="status">{players.length ? "No matches. Try another player or team code." : "No players qualified this season."}</p>}
    </section>
  );
}

export default function AdvancedStats({ season, selected }: { season: HistorySeason; selected: Selection }) {
  const rankings = teamRankings(season.teams);
  return (
    <>
      <section className="advanced-comparison" aria-label={`${season.season} team efficiency`}>
        {!season.player_efficiency && (
          <p className="history-help">This archive includes only offensive efficiency. Defensive and player stats are unavailable.</p>
        )}
        <div className="team-grid">
          <TeamEfficiency team={selected[0]} rankings={rankings} series="first" />
          <TeamEfficiency team={selected[1]} rankings={rankings} series="second" />
        </div>
        <p className="comparison-note">
          EPA is expected points added. Success rate is the share of rated runs and passes with positive EPA.
          {" "}Defense shows what opponents gained. Net EPA/play subtracts EPA allowed per play from offensive EPA per play.
        </p>
      </section>
      <LeagueRankings teams={season.teams} selected={selected} rankings={rankings} season={season.season} />
      <PlayerRankings season={season} />
    </>
  );
}

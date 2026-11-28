import { useState, type MouseEvent } from "react";

import type { SnapshotTeam } from "../lib/snapshot";

type Measure = "points_for" | "points_against";
type ChartTeams = [SnapshotTeam, SnapshotTeam];

const measures = {
  points_for: { label: "Points scored", average: "trailing_3_points_for" },
  points_against: { label: "Points allowed", average: "trailing_3_points_against" },
} as const;

const averages = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const plotWidth = 1000;
const plotHeight = 256;
const inset = 10;
const plotRight = plotWidth - inset;
const plotBottom = plotHeight - inset;

function ScoringPlot({
  teams,
  measure,
  gameCount,
  activeGame,
  onInspect,
}: {
  teams: ChartTeams;
  measure: Measure;
  gameCount: number;
  activeGame: number;
  onInspect: (gameNumber: number) => void;
}) {
  const gameSpan = Math.max(gameCount - 1, 1);
  const high = Math.max(...teams.flatMap((team) => team.games.map((game) => game[measure])));
  const tickStep = Math.max(5, Math.ceil(high / 20) * 5);
  const top = tickStep * 4;
  const ticks = [top, top - tickStep, tickStep * 2, tickStep, 0];
  const gameTicks = gameCount >= 8
    ? [1, Math.ceil(gameCount / 4), Math.ceil(gameCount / 2), Math.ceil(3 * gameCount / 4), gameCount]
    : [...new Set([1, Math.ceil(gameCount / 2), gameCount])];
  const x = (gameNumber: number) => inset + ((gameNumber - 1) / gameSpan) * (plotRight - inset);
  const y = (points: number) => plotBottom - (points / top) * (plotBottom - inset);
  const averageKey = measures[measure].average;

  function inspectPointer(event: MouseEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const localX = ((event.clientX - bounds.left) / bounds.width) * plotWidth;
    const index = Math.round(((localX - inset) / (plotRight - inset)) * gameSpan);
    onInspect(Math.min(gameCount, Math.max(1, index + 1)));
  }

  return (
    <div aria-hidden="true">
      <p className="chart-y-title">Points</p>
      <div className="chart-layout">
        <div className="chart-y">
          {ticks.map((tick) => (
            <span key={tick} style={{ top: `${y(tick) / plotHeight * 100}%` }}>{tick}</span>
          ))}
        </div>
        <div className="chart-view">
          <svg
            className="chart-svg"
            viewBox={`0 0 ${plotWidth} ${plotHeight}`}
            preserveAspectRatio="none"
            onClick={inspectPointer}
            onPointerMove={(event) => {
              if (event.pointerType === "mouse") {
                inspectPointer(event);
              }
            }}
          >
            {ticks.map((tick) => (
              <line key={tick} className="chart-rule" x1={inset} x2={plotRight} y1={y(tick)} y2={y(tick)} />
            ))}
            <line
              className="chart-crosshair"
              x1={x(activeGame)}
              x2={x(activeGame)}
              y1={inset}
              y2={plotBottom}
            />
            {teams.map((team, index) => {
              const coordinates = team.games.flatMap((game) => {
                const average = game[averageKey];
                return average === null ? [] : [[x(game.game_number), y(average)]];
              });
              const line = coordinates.map(([left, top], point) => `${point === 0 ? "M" : "L"} ${left} ${top}`).join(" ");
              return (
                <g key={team.franchise_id} className={index === 0 ? "series-first" : "series-second"}>
                  <path className="chart-line" d={line} />
                  {coordinates.length === 1 && (
                    <circle className="chart-average-point" cx={coordinates[0][0]} cy={coordinates[0][1]} r="4" />
                  )}
                  {team.games.map((game) => (
                    index === 0
                      ? <circle className="chart-point" key={game.game_id} cx={x(game.game_number)} cy={y(game[measure])} r="4" />
                      : <rect className="chart-point" key={game.game_id} x={x(game.game_number) - 4} y={y(game[measure]) - 4} width="8" height="8" />
                  ))}
                </g>
              );
            })}
          </svg>
          <div className="chart-x">
            {gameTicks.map((tick) => (
              <span key={tick} style={{ left: `${x(tick) / plotWidth * 100}%` }}>{tick}</span>
            ))}
          </div>
          <p className="axis-caption">Completed game</p>
        </div>
      </div>
    </div>
  );
}

function GameInspector({
  teams,
  measure,
  activeGame,
  gameCount,
  onInspect,
}: {
  teams: ChartTeams;
  measure: Measure;
  activeGame: number;
  gameCount: number;
  onInspect: (gameNumber: number) => void;
}) {
  return (
    <div className="game-inspector">
      <div className="filter">
        <label htmlFor="game-to-inspect">Inspect completed game</label>
        <select
          id="game-to-inspect"
          value={activeGame}
          onChange={(event) => onInspect(Number(event.target.value))}
        >
          {Array.from({ length: gameCount }, (_, index) => (
            <option key={index + 1} value={index + 1}>Game {index + 1}</option>
          ))}
        </select>
      </div>
      <dl className="game-tooltip" aria-label={`Game ${activeGame}, ${measures[measure].label.toLowerCase()}`}>
        {teams.map((team, index) => {
          const game = team.games[activeGame - 1];
          const average = game?.[measures[measure].average];
          return (
            <div key={team.franchise_id} className={index === 0 ? "series-first" : "series-second"}>
              <dt className="series-label">{team.team_name}</dt>
              <dd>
                {game
                  ? <>
                      <strong>{game[measure]} points</strong>
                      <span>Week {game.week} {game.is_home ? "vs." : "at"} {game.opponent_franchise_id}</span>
                      {average != null && <span>{averages.format(average)} three-game average</span>}
                    </>
                  : <span>No final result for Game {activeGame}.</span>}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

function ScoreTables({ teams }: { teams: ChartTeams }) {
  return (
    <details className="score-tables">
      <summary>Game-by-game scores</summary>
      {teams.map((team) => (
        team.games.length
          ? (
            <div
              className="score-table"
              key={team.franchise_id}
              role="region"
              aria-labelledby={`scores-${team.franchise_id}`}
              tabIndex={0}
            >
              <table>
                <caption id={`scores-${team.franchise_id}`}>{team.team_name}</caption>
                <thead>
                  <tr>
                    <th scope="col">Game</th>
                    <th scope="col">Week</th>
                    <th scope="col">Opponent</th>
                    <th scope="col">Scored</th>
                    <th scope="col">Allowed</th>
                    <th scope="col">3-game scored</th>
                    <th scope="col">3-game allowed</th>
                  </tr>
                </thead>
                <tbody>
                  {team.games.map((game) => (
                    <tr key={game.game_id}>
                      <th scope="row">{game.game_number}</th>
                      <td>{game.week}</td>
                      <td>{game.is_home ? "vs." : "at"} {game.opponent_franchise_id}</td>
                      <td>{game.points_for}</td>
                      <td>{game.points_against}</td>
                      <td>{game.trailing_3_points_for === null ? "—" : averages.format(game.trailing_3_points_for)}</td>
                      <td>{game.trailing_3_points_against === null ? "—" : averages.format(game.trailing_3_points_against)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
          : <p key={team.franchise_id}>No final results for {team.team_name}.</p>
      ))}
    </details>
  );
}

export default function ScoringTrends({ teams }: { teams: ChartTeams }) {
  const [measure, setMeasure] = useState<Measure>("points_for");
  const [inspectedGame, setInspectedGame] = useState<number | null>(null);
  const gameCount = Math.max(...teams.map((team) => team.games.length));
  const activeGame = Math.min(inspectedGame ?? gameCount, gameCount);

  return (
    <section className="trends" aria-labelledby="trends-title">
      <div className="trends-heading">
        <h2 id="trends-title">Scoring trends</h2>
        {gameCount > 0 && (
          <fieldset className="measure-toggle">
            <legend className="visually-hidden">Scoring measure</legend>
            {(["points_for", "points_against"] as const).map((value) => (
              <label key={value}>
                <input
                  className="visually-hidden"
                  type="radio"
                  name="scoring-measure"
                  checked={measure === value}
                  onChange={() => setMeasure(value)}
                />
                <span>{measures[value].label}</span>
              </label>
            ))}
          </fieldset>
        )}
      </div>

      {gameCount === 0 ? <p>No final results to chart for the selected teams.</p> : (
        <>
          <figure>
            <figcaption>
              <ul className="chart-legend" role="list">
                {teams.map((team, index) => (
                  <li key={team.franchise_id} className={`series-label series-${index === 0 ? "first" : "second"}`}>
                    {team.team_name}
                  </li>
                ))}
              </ul>
              <p>Markers show final scores. Lines show the average of the last three completed games.</p>
            </figcaption>
            <ScoringPlot
              teams={teams}
              measure={measure}
              gameCount={gameCount}
              activeGame={activeGame}
              onInspect={setInspectedGame}
            />
            <GameInspector
              teams={teams}
              measure={measure}
              gameCount={gameCount}
              activeGame={activeGame}
              onInspect={setInspectedGame}
            />
          </figure>
          <ScoreTables teams={teams} />
        </>
      )}
    </section>
  );
}

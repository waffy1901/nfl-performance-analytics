import { useState } from "react";
import { efficiency, median, type Unit } from "../../lib/efficiency";
import type { HistoryTeam } from "../../lib/history";
import { epa, percent, playCount } from "./format";

function scale(values: number[], isRate: boolean) {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const padding = Math.max((max - min) * 0.08, 0.01);
  const low = Math.floor(Math.max(isRate ? 0 : -Infinity, min - padding) * 100);
  const high = Math.ceil(Math.min(isRate ? 1 : Infinity, max + padding) * 100);
  const ticks = Array.from({ length: 5 }, (_, i) => Math.round(low + (high - low) * i / 4) / 100);
  return {
    ticks: [...new Set(ticks)],
    position: (value: number) => `${(value * 100 - low) / (high - low) * 100}%`,
  };
}

export default function EfficiencyPlot({ teams, selected, unit }: {
  teams: HistoryTeam[];
  selected: [HistoryTeam, HistoryTeam];
  unit: Unit;
}) {
  const [inspected, setInspected] = useState(selected[0].franchise_id);
  const points = teams.flatMap((team) => {
    const stats = efficiency(team, unit);
    if (stats?.epa_per_play == null || stats.success_rate === null) return [];
    return [{ team, x: stats.success_rate, y: stats.epa_per_play, stats }];
  });
  const missing = teams.filter((team) => !points.some((point) => point.team === team));
  if (!points.length) return <p role="status">No teams have rated {unit} plays available.</p>;
  const active = points.find(({ team }) => team.franchise_id === inspected) ?? points[0];
  const horizontal = points.map(({ x }) => x);
  const vertical = points.map(({ y }) => y);
  const xAxis = scale(horizontal, true);
  const yAxis = scale(vertical, false);
  const midX = median(horizontal)!;
  const midY = median(vertical)!;
  const allowed = unit === "defense" ? " allowed" : "";
  return (
    <figure className="efficiency-plot" aria-label={`League ${unit} efficiency`}>
      <ul className="chart-legend">
        {selected.map((team, index) => (
          <li key={team.franchise_id} className={`series-label series-${index === 0 ? "first" : "second"}`}>
            {team.franchise_id}
          </li>
        ))}
        <li className="median-label">League median</li>
      </ul>
      <p className="chart-y-title">EPA/play{allowed}</p>
      <div className="scatter">
        {yAxis.ticks.map((tick) => (
          <div key={tick} className="scatter-y" style={{ bottom: yAxis.position(tick) }}>
            <span>{tick.toFixed(2)}</span>
          </div>
        ))}
        {xAxis.ticks.map((tick) => (
          <div key={tick} className="scatter-x" style={{ left: xAxis.position(tick) }}>
            <span>{Math.round(tick * 100)}%</span>
          </div>
        ))}
        <div className="median-x" style={{ left: xAxis.position(midX) }} />
        <div className="median-y" style={{ bottom: yAxis.position(midY) }} />
        {points.map(({ team, x, y }) => {
          const id = team.franchise_id;
          const series = team === selected[0] ? "series-first" : team === selected[1] ? "series-second" : "";
          return (
            <button
              key={id}
              type="button"
              tabIndex={-1}
              className={`scatter-dot ${series}`}
              aria-label={`Inspect ${team.team_name}`}
              aria-pressed={active.team === team}
              style={{ left: xAxis.position(x), bottom: yAxis.position(y) }}
              onClick={() => setInspected(id)}
              onPointerEnter={(event) => { if (event.pointerType === "mouse") setInspected(id); }}
            />
          );
        })}
      </div>
      <p className="axis-caption">Success rate{allowed}</p>
      <div className="plot-inspector filter">
        <label htmlFor="inspect-efficiency">Inspect team</label>
        <select id="inspect-efficiency" value={active.team.franchise_id} onChange={(e) => setInspected(e.target.value)}>
          {points.map(({ team }) => <option key={team.franchise_id} value={team.franchise_id}>{team.team_name}</option>)}
        </select>
        <div aria-live="polite" aria-atomic="true" className="plot-values">
          <span>EPA/play <strong>{epa(active.y)}</strong></span>
          <span>Success <strong>{percent(active.x)}</strong></span>
          <span>Rated / eligible <strong>{playCount(active.stats)}</strong></span>
        </div>
      </div>
      <figcaption>
        <p>League median across {points.length} teams · {epa(midY)} EPA/play · {percent(midX)} success</p>
        {!!missing.length && <p>Unavailable for {missing.map(({ franchise_id }) => franchise_id).join(", ")}.</p>}
      </figcaption>
    </figure>
  );
}

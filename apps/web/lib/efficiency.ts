import type { EfficiencyBoard, HistoryTeam } from "./history";

export type Unit = "offense" | "defense";

export function efficiency(team: HistoryTeam, unit: Unit) {
  return unit === "offense" ? team : team.defense;
}

export function netEpa(team: HistoryTeam) {
  const allowed = team.defense?.epa_per_play;
  if (team.epa_per_play === null || allowed == null) return null;
  // The archive reports each side to three decimals. Keep equal differences tied.
  return Math.round((team.epa_per_play - allowed) * 1000) / 1000;
}

export function rankBy<T>(items: T[], metric: (item: T) => number | null, lowerIsBetter = false) {
  const ordered = items.map((item) => ({ item, value: metric(item) })).sort((a, b) => {
    if (a.value === b.value) return 0;
    if (a.value === null) return 1;
    if (b.value === null) return -1;
    return lowerIsBetter ? a.value - b.value : b.value - a.value;
  });
  let rank = 0;
  return ordered.map(({ item, value }, index) => {
    if (value !== ordered[index - 1]?.value) rank = index + 1;
    return { item, value, rank: value === null ? null : rank };
  });
}

export function teamRankings(teams: HistoryTeam[]) {
  function ranks(unit: Unit) {
    return {
      epa: rankBy(teams, (team) => efficiency(team, unit)?.epa_per_play ?? null, unit === "defense"),
      success: rankBy(teams, (team) => efficiency(team, unit)?.success_rate ?? null, unit === "defense"),
    };
  }
  return {
    offense: ranks("offense"),
    defense: ranks("defense"),
    net: rankBy(teams, netEpa),
  };
}

export function median(values: number[]) {
  if (!values.length) return null;
  const sorted = values.toSorted((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

export function playerEfficiency({ players }: EfficiencyBoard) {
  const yards = players.reduce((sum, player) => sum + player.yards, 0);
  const count = players.reduce((sum, player) => sum + player.opportunities, 0);
  return {
    average: count ? yards / count : null,
    players: players.map((player) => ({
      ...player,
      rate: player.yards / player.opportunities,
      aboveAverage: (player.yards * count - yards * player.opportunities) / count,
    })),
  };
}

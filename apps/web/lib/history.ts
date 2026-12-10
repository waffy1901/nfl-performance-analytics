import validateIndex from "./generated/validate-history-index.cjs";
import validateReplay from "./generated/validate-history-passing-replay.cjs";
import validateSeason from "./generated/validate-history.cjs";

export const HISTORY_PATH = "/data/v1/history.json";

export const leaderboardMetrics = {
  passing_yards: "Passing yards",
  rushing_yards: "Rushing yards",
  receiving_yards: "Receiving yards",
} as const;

export type LeaderboardMetric = keyof typeof leaderboardMetrics;

export type TeamRecord = {
  franchise_id: string;
  team_name: string;
  wins: number;
  losses: number;
  ties: number;
  points_for: number;
  points_against: number;
};

export type HistoryEntry = {
  season: number;
  sha256: string;
  passing_replay_sha256?: string;
  teams: TeamRecord[];
};

export type HistoryIndex = { schema_version: 1; seasons: HistoryEntry[] };

export type Offense = {
  passing_yards: number | null;
  rushing_yards: number | null;
  epa_per_play: number | null;
  success_rate: number | null;
  rated_plays: number;
  eligible_plays: number;
};

type Week = Offense & { week: number; opponent_franchise_id: string };
export type HistoryTeam = TeamRecord & Offense & { weeks: Week[] };

export type Leader = { player_id: string; player_name: string; franchise_ids: string[]; yards: number };

export type HistorySeason = {
  schema_version: 1;
  season: number;
  teams: HistoryTeam[];
  leaderboards: Record<LeaderboardMetric, Leader[]>;
};

export type PassingReplay = {
  schema_version: 1;
  season: number;
  weeks: { week: number; leaders: Leader[] }[];
};

export function historySeasonPath({ season, sha256 }: HistoryEntry): string {
  return `/data/v1/history/${season}-${sha256}.json`;
}

export function passingReplayPath(season: number, checksum: string): string {
  return `/data/v1/history/${season}-passing-replay-${checksum}.json`;
}

export function readHistoryIndex(value: unknown): HistoryIndex {
  if (!validateIndex(value)) {
    throw new Error("Unsupported historical index");
  }
  const index = value as HistoryIndex;
  if (index.seasons.some(({ season }, i) => i > 0 && season >= index.seasons[i - 1].season)) {
    throw new Error("Invalid historical season ordering");
  }
  return index;
}

export function readHistorySeason(value: unknown, expected: number): HistorySeason {
  if (!validateSeason(value) || (value as HistorySeason).season !== expected) {
    throw new Error("Unsupported historical season");
  }
  return value as HistorySeason;
}

export function readPassingReplay(value: unknown, season: HistorySeason): PassingReplay {
  if (!validateReplay(value)) throw new Error("Unsupported passing replay");
  const replay = value as PassingReplay;
  const lastWeek = Math.max(...season.teams.flatMap((team) => team.weeks.map(({ week }) => week)));
  if (replay.season !== season.season || replay.weeks.length !== lastWeek ||
    replay.weeks.some(({ week }, index) => week !== index + 1)) {
    throw new Error("Invalid passing replay weeks or season");
  }
  const expected = season.leaderboards.passing_yards;
  const final = replay.weeks[lastWeek - 1].leaders;
  if (final.length !== expected.length || final.some((player, index) =>
    player.player_id !== expected[index].player_id || player.yards !== expected[index].yards)) {
    throw new Error("Final passing replay frame disagrees with the leaderboard");
  }
  return replay;
}

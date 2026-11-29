import validateIndex from "./generated/validate-history-index.cjs";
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

type Leader = { player_id: string; player_name: string; franchise_ids: string[]; yards: number };

export type HistorySeason = {
  schema_version: 1;
  season: number;
  teams: HistoryTeam[];
  leaderboards: Record<LeaderboardMetric, Leader[]>;
};

export function historySeasonPath({ season, sha256 }: HistoryEntry): string {
  return `/data/v1/history/${season}-${sha256}.json`;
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

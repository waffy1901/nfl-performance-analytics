import validateSnapshot from "./generated/validate-snapshot.cjs";

export const SNAPSHOT_PATH = "/data/v1/snapshot.json";

export type SnapshotGame = {
  game_id: string;
  game_number: number;
  week: number;
  game_date: string;
  opponent_franchise_id: string;
  is_home: boolean;
  points_for: number;
  points_against: number;
  trailing_3_points_for: number | null;
  trailing_3_points_against: number | null;
};

export type SnapshotTeam = {
  franchise_id: string;
  team_name: string;
  games_listed: number;
  games_played: number;
  games_scheduled: number;
  games_unresolved: number;
  wins: number;
  losses: number;
  ties: number;
  win_percentage: number | null;
  points_for: number | null;
  points_against: number | null;
  point_differential: number | null;
  league_rank: number | null;
  games: SnapshotGame[];
};

export type SnapshotSeason = {
  season: number;
  source_revision: string;
  retrieved_at: string;
  first_final_date: string | null;
  last_final_date: string | null;
  stale_after: string | null;
  teams: SnapshotTeam[];
};

export type Snapshot = {
  schema_version: 1;
  metric_definition_version: 1;
  snapshot_id: string;
  generated_at: string;
  source: {
    url: string;
    attribution: string;
    license: string;
    license_url: string;
  };
  seasons: SnapshotSeason[];
};

export function readSnapshot(value: unknown): Snapshot {
  if (!validateSnapshot(value)) {
    throw new Error("Unsupported or invalid v1 snapshot");
  }

  const snapshot = value as Snapshot;
  if (!Number.isFinite(Date.parse(snapshot.generated_at))) {
    throw new Error("Snapshot contains an invalid generation time");
  }

  const seasonIds = new Set(snapshot.seasons.map(({ season }) => season));
  if (seasonIds.size !== snapshot.seasons.length) {
    throw new Error("Snapshot contains duplicate seasons");
  }

  for (const season of snapshot.seasons) {
    const dates = [season.retrieved_at, season.first_final_date, season.last_final_date, season.stale_after];
    if (dates.some((date) => date !== null && !Number.isFinite(Date.parse(date)))) {
      throw new Error("Snapshot contains invalid season coverage dates");
    }
    const teamIds = new Set(season.teams.map(({ franchise_id }) => franchise_id));
    if (teamIds.size < 2 || teamIds.size !== season.teams.length) {
      throw new Error("Snapshot contains invalid team coverage");
    }
    for (const team of season.teams) {
      if (team.games.some((game, index) =>
        game.game_number !== index + 1 || !teamIds.has(game.opponent_franchise_id)
      )) {
        throw new Error("Snapshot contains invalid game coverage");
      }
    }
  }

  return snapshot;
}

export function seasonIsDelayed(
  { stale_after }: Pick<SnapshotSeason, "stale_after">,
  now: number,
): boolean {
  return stale_after !== null && now > Date.parse(stale_after);
}

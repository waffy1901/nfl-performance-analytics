import assert from "node:assert/strict";
import { test } from "node:test";
import { median, playerEfficiency, rankBy, teamRankings } from "../lib/efficiency.ts";
import type { HistoryTeam } from "../lib/history.ts";

function team(id: string, offense: number | null, defense: number | null): HistoryTeam {
  return {
    franchise_id: id, team_name: id, wins: 0, losses: 0, ties: 0,
    points_for: 0, points_against: 0, passing_yards: null, rushing_yards: null, weeks: [],
    epa_per_play: offense, success_rate: offense === null ? null : 0.5,
    rated_plays: offense === null ? 0 : 2, eligible_plays: 2,
    defense: {
      epa_per_play: defense, success_rate: defense === null ? null : 0,
      rated_plays: defense === null ? 0 : 2, eligible_plays: 2,
    },
  };
}

test("rank higher offense and lower EPA allowed first, keep zeros, and leave missing values unranked", () => {
  const teams = [
    team("ATL", 0.3, 0.2), team("CHI", 0.1, 0), team("GB", 0, -0.1),
    team("PIT", null, -0.1), team("SEA", -0.1, null),
  ];
  const ranks = teamRankings(teams);
  assert.deepEqual(ranks.offense.epa.map(({ value }) => value), [0.3, 0.1, 0, -0.1, null]);
  assert.deepEqual(ranks.defense.epa.map(({ item }) => item.franchise_id), ["GB", "PIT", "CHI", "ATL", "SEA"]);
  assert.deepEqual(ranks.defense.epa.map(({ rank }) => rank), [1, 1, 3, 4, null]);
  assert.deepEqual(ranks.defense.success.map(({ rank }) => rank), [1, 1, 1, 1, null]);
  assert.deepEqual(ranks.net.map(({ rank }) => rank), [1, 1, 1, null, null]);
  assert.deepEqual(ranks.net.map(({ value }) => value), [0.1, 0.1, 0.1, null, null]);
});

test("league medians handle odd and even team counts and negative values", () => {
  assert.equal(median([0.4, -0.2, 0]), 0);
  assert.equal(median([0, 0.1, -0.2, -1]), -0.1);
  assert.equal(median([]), null);
});

test("player yardage relative to average weights each opportunity and ranks before rounding", () => {
  const player = { franchise_ids: ["ATL", "PIT"], player_name: "Traded player" };
  const { average, players } = playerEfficiency({
    minimum: 200,
    players: [
      { ...player, player_id: "00-0000001", yards: 1200, opportunities: 200 },
      { ...player, player_id: "00-0000002", yards: 3200, opportunities: 400 },
      { ...player, player_id: "00-0000003", yards: 1600, opportunities: 200 },
    ],
  });
  assert.equal(average, 7.5);
  assert.deepEqual(players.map((p) => p.rate), [6, 8, 8]);
  assert.deepEqual(players.map((p) => p.aboveAverage), [-300, 200, 100]);
  assert.deepEqual(rankBy(players, (p) => p.rate).map(({ rank }) => rank), [1, 1, 3]);
  assert.deepEqual(rankBy([7.501, 7.502], (n) => n).map(({ rank }) => rank), [1, 2]);
  assert.deepEqual(playerEfficiency({ minimum: 200, players: [] }), { average: null, players: [] });
});

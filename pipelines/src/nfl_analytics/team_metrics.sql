CREATE TEMP VIEW regular_season_appearances AS
SELECT
    season, game_id, week, game_date, kickoff_at, status,
    away_franchise_id AS franchise_id,
    away_team_name AS team_name,
    home_franchise_id AS opponent_franchise_id,
    false AS is_home,
    away_score AS points_for,
    home_score AS points_against
FROM schedules
WHERE game_type = 'REG'
UNION ALL
SELECT
    season, game_id, week, game_date, kickoff_at, status,
    home_franchise_id, home_team_name, away_franchise_id, true, home_score, away_score
FROM schedules
WHERE game_type = 'REG';

CREATE TABLE team_game AS
SELECT
    season, franchise_id, game_id, week, game_date,
    make_timestamp(epoch_us(kickoff_at)) AS kickoff_at_utc,
    opponent_franchise_id, is_home,
    row_number() OVER chronology AS game_number,
    points_for, points_against,
    points_for - points_against AS point_differential,
    CASE
        WHEN points_for > points_against THEN 'W'
        WHEN points_for < points_against THEN 'L'
        ELSE 'T'
    END AS outcome,
    CASE WHEN count(*) OVER recent = 3 THEN avg(points_for) OVER recent END
        AS trailing_3_points_for,
    CASE WHEN count(*) OVER recent = 3 THEN avg(points_against) OVER recent END
        AS trailing_3_points_against
FROM regular_season_appearances
WHERE status = 'final'
WINDOW
    chronology AS (
        PARTITION BY season, franchise_id
        ORDER BY game_date, kickoff_at NULLS LAST, game_id
    ),
    recent AS (chronology ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
ORDER BY season, franchise_id, game_number;

CREATE TABLE team_season AS
WITH coverage AS (
    SELECT
        season, franchise_id, team_name,
        count(*) AS games_listed,
        count(*) FILTER (WHERE status = 'scheduled') AS games_scheduled,
        count(*) FILTER (WHERE status = 'unresolved') AS games_unresolved
    FROM regular_season_appearances
    GROUP BY season, franchise_id, team_name
), totals AS (
    SELECT
        season, franchise_id,
        count(*) AS games_played,
        count(*) FILTER (WHERE outcome = 'W') AS wins,
        count(*) FILTER (WHERE outcome = 'L') AS losses,
        count(*) FILTER (WHERE outcome = 'T') AS ties,
        sum(points_for)::BIGINT AS points_for,
        sum(points_against)::BIGINT AS points_against,
        min(game_date) AS first_final_date,
        max(game_date) AS last_final_date
    FROM team_game
    GROUP BY season, franchise_id
), records AS (
    SELECT
        coverage.season, coverage.franchise_id, coverage.team_name,
        coverage.games_listed, coverage.games_scheduled, coverage.games_unresolved,
        coalesce(totals.games_played, 0) AS games_played,
        coalesce(totals.wins, 0) AS wins,
        coalesce(totals.losses, 0) AS losses,
        coalesce(totals.ties, 0) AS ties,
        (2 * totals.wins + totals.ties) / (2 * totals.games_played) AS win_percentage,
        totals.points_for, totals.points_against,
        totals.points_for - totals.points_against AS point_differential,
        totals.first_final_date, totals.last_final_date
    FROM coverage
    LEFT JOIN totals USING (season, franchise_id)
)
SELECT
    *,
    CASE WHEN games_played > 0 THEN
        rank() OVER (PARTITION BY season ORDER BY win_percentage DESC NULLS LAST)
    END AS league_rank
FROM records
ORDER BY season, franchise_id;

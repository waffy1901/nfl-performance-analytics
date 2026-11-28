# NFL Performance Analytics

The dashboard will compare NFL teams using regular-season results, scoring trends, and league rankings. It features the Atlanta Falcons and Pittsburgh Steelers by default. The project targets $0/month in infrastructure costs.

The foundation includes a static Next.js homepage with featured-team labels, a Python package scaffold, and fixture-based pull request checks. See the [architecture](docs/architecture.md) and [GitHub roadmap](https://github.com/waffy1901/nfl-performance-analytics/issues/1).

## Project phases

1. Establish the monorepo, reproducible setup, and static export. [#2](https://github.com/waffy1901/nfl-performance-analytics/issues/2)
2. Ingest nflverse results and reconcile regular-season metrics. [#3](https://github.com/waffy1901/nfl-performance-analytics/issues/3) · [#4](https://github.com/waffy1901/nfl-performance-analytics/issues/4)
3. Publish the versioned snapshot and build the team comparison dashboard. [#5](https://github.com/waffy1901/nfl-performance-analytics/issues/5) · [#6](https://github.com/waffy1901/nfl-performance-analytics/issues/6)
4. Verify freshness and rollback before enabling scheduled refreshes, then expand coverage. [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8) · [#7](https://github.com/waffy1901/nfl-performance-analytics/issues/7)

## Local development

Run commands from the repository root. Use the Node.js version in `.nvmrc` (run `nvm install` if you use nvm). Install uv 0.13.10 to provision the Python version in `.python-version`. [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

```sh
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000) for the web app. These are the web checks run by pull request CI.

```sh
npm run lint
npm run typecheck
npm run build
npm test
```

Run the Python checks from the same directory.

```sh
uv sync --locked
uv run --locked --offline ruff check .
uv run --locked --offline pytest
```

Dependency setup uses public package registries. The app and tests use the checked-in fixture in `tests/fixtures/` and require no credentials or live NFL feed. Keep raw downloads and pipeline outputs under `data/`.

## Static export and Netlify

`npm run build` writes the deployable site to `apps/web/out`. Preview the export with a plain static file server after setting up Python.

```sh
uv run --locked python -m http.server 4173 --bind 127.0.0.1 --directory apps/web/out
```

Open [localhost:4173](http://localhost:4173). For a manual Netlify deploy, upload the prebuilt `apps/web/out` folder. A Netlify build of this foundation can use these monorepo settings. [Manual deploys](https://docs.netlify.com/deploy/create-deploys/#drag-and-drop) · [Monorepo settings](https://docs.netlify.com/build/configure-builds/monorepos/)

| Setting | Value |
| --- | --- |
| Base directory | Repository root (leave blank) |
| Package directory | `apps/web` |
| Build command | `npm run build` |
| Publish directory | `apps/web/out` |
| Build environment variable | `NETLIFY_NEXT_PLUGIN_SKIP=true` |

Production publishing from GitHub Actions is tracked in [issue #5](https://github.com/waffy1901/nfl-performance-analytics/issues/5).

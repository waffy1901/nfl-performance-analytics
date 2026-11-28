import featuredTeams from "../../../tests/fixtures/featured-teams.json";

export default function HomePage() {
  return (
    <main>
      <header className="intro">
        <h1>NFL Performance Analytics</h1>
        <p>The dashboard will compare NFL teams using regular-season results and scoring trends.</p>
      </header>
      <section aria-labelledby="featured-teams">
        <h2 id="featured-teams">Featured teams</h2>
        <ul className="team-grid" role="list">
          {featuredTeams.map(({ id, name }) => (
            <li key={id} data-team={id}>
              <span className="team-code">{id}</span>
              <strong>{name}</strong>
            </li>
          ))}
        </ul>
        <p className="data-status">Season results will appear once the data pipeline is ready.</p>
      </section>
    </main>
  );
}

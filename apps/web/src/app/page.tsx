import { HealthIndicator } from "@/components/health-indicator";

const navigation = [
  { label: "Overview", icon: "◫", href: "#overview", active: true },
  { label: "Infrastructure", icon: "▦", href: "#infrastructure" },
  { label: "Incidents", icon: "◎", soon: true },
  { label: "Changes", icon: "↗", soon: true },
];

export default function Home() {
  return (
    <main className="app-shell">
      <aside className="sidebar" aria-label="Main navigation">
        <a className="brand" href="#overview" aria-label="OpsPilot home">
          <span className="brand-mark" aria-hidden="true"><span /><span /><span /></span>
          <span className="brand-name">Ops<span>Pilot</span><small>BY UTS</small></span>
        </a>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="nav-list">
          {navigation.map((item) => {
            const contents = <><span className="nav-icon" aria-hidden="true">{item.icon}</span>{item.label}{item.soon && <span className="nav-soon">Soon</span>}</>;
            return item.href ? (
              <a key={item.label} className={`nav-item${item.active ? " active" : ""}`} href={item.href}>{contents}</a>
            ) : (
              <span key={item.label} className="nav-item" aria-disabled="true">{contents}</span>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
          <span className="nav-item" aria-disabled="true"><span className="nav-icon" aria-hidden="true">⚙</span>Settings<span className="nav-soon">Soon</span></span>
          <div className="sidebar-note">A clearer view of your<br />technology operations.</div>
          <span className="version-label">OPSPILOT · FOUNDATION</span>
        </div>
      </aside>

      <section className="main-panel" id="overview">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-separator">/</span><strong>Overview</strong></div>
          <div className="topbar-right"><span className="environment-tag"><i />Development</span><span className="topbar-divider" /><span className="uts-label">URODIN TECH SYSTEMS</span></div>
        </header>

        <div className="content">
          <div className="page-heading">
            <div><div className="eyebrow">OPERATIONS WORKSPACE</div><h1>Good to have you here.</h1><p>Your operational workspace is ready to take shape.</p></div>
            <div className="heading-date"><span className="calendar-icon" aria-hidden="true">▦</span><span>Workspace overview</span></div>
          </div>

          <section className="welcome-card" aria-labelledby="welcome-title">
            <div className="welcome-copy"><span className="welcome-kicker">A SOLID FOUNDATION</span><h2 id="welcome-title">Operations, with more clarity.</h2><p>OpsPilot brings your infrastructure and IT workflows into one considered workspace. Connect your services to start building a live operational picture.</p><a className="text-link" href="#infrastructure">Explore the workspace <span aria-hidden="true">→</span></a></div>
            <div className="orbit-art" aria-hidden="true"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="orbit-core"><span className="brand-mark large"><span /><span /><span /></span></div><i className="orbit-node node-one" /><i className="orbit-node node-two" /><i className="orbit-node node-three" /></div>
            <span className="card-index">01 <span>/ 04</span></span>
          </section>

          <div className="section-heading"><div><span className="eyebrow">SYSTEM STATUS</span><h2>Platform connectivity</h2></div><span className="refresh-note"><span className="refresh-glyph" aria-hidden="true">↻</span>Updates every 30 seconds</span></div>
          <section className="status-grid" aria-label="Platform status">
            <article className="status-card api-card"><div className="status-card-top"><span className="service-icon api-icon" aria-hidden="true">⌘</span><span className="service-label">SERVICE</span></div><h3>Backend API</h3><p>Readiness endpoint</p><HealthIndicator /><div className="endpoint">GET <code>/api/v1/health/ready</code></div></article>
            <article className="status-card setup-card"><div className="status-card-top"><span className="service-icon setup-icon" aria-hidden="true">✳</span><span className="service-label">GETTING STARTED</span></div><h3>Connect your workspace</h3><p>Operational data will appear here as services are configured.</p><div className="setup-foot"><span className="setup-empty-icon" aria-hidden="true">＋</span><span>No services configured yet</span></div></article>
          </section>

          <section className="next-step" id="infrastructure"><div className="next-step-icon" aria-hidden="true">↗</div><div><span className="eyebrow">YOUR NEXT STEP</span><h2>Start with your infrastructure</h2><p>Once connected, your infrastructure inventory and service status can live here.</p></div><span className="coming-soon">SETUP IN PROGRESS</span></section>
          <footer className="footer"><span>OpsPilot <span className="footer-dot">·</span> An internal UTS product foundation</span><span>Built for clearer operations.</span></footer>
        </div>
      </section>
    </main>
  );
}

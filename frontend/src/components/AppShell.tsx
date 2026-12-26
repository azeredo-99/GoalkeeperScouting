import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useShortlist } from "../lib/shortlist";

const navItems = [
  { to: "/discover", label: "Discover" },
  { to: "/compare", label: "Compare" },
  { to: "/scouting-profiles", label: "Scouting Profiles" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const shortlistCount = useShortlist().length;

  return (
    <div className="app-shell">
      <aside
        className="app-sidebar"
        style={{
          flexShrink: 0,
          borderRight: "1px solid var(--color-border)",
          padding: "var(--space-5) var(--space-4)",
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div className="app-brand" style={{ marginBottom: "var(--space-7)" }}>
          <div style={{ fontSize: 15, fontWeight: 800, letterSpacing: "0.02em" }}>GOALKEEPER</div>
          <div
            style={{
              fontSize: 15,
              fontWeight: 800,
              letterSpacing: "0.02em",
              color: "var(--color-accent-text)",
            }}
          >
            SCOUTING
          </div>
        </div>

        <nav className="app-nav" aria-label="Main" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              style={({ isActive }) => ({
                padding: "10px 12px",
                borderRadius: "var(--radius-sm)",
                fontSize: 13,
                fontWeight: 600,
                color: isActive ? "var(--color-text)" : "var(--color-text-secondary)",
                background: isActive ? "var(--color-accent-soft)" : "transparent",
                borderLeft: isActive
                  ? "2px solid var(--color-accent)"
                  : "2px solid transparent",
              })}
            >
              {item.label}
            </NavLink>
          ))}
          <NavLink
            to="/shortlist"
            style={({ isActive }) => ({
              padding: "10px 12px",
              borderRadius: "var(--radius-sm)",
              fontSize: 13,
              fontWeight: 600,
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              color: isActive ? "var(--color-text)" : "var(--color-text-secondary)",
              background: isActive ? "var(--color-accent-soft)" : "transparent",
              borderLeft: isActive ? "2px solid var(--color-accent)" : "2px solid transparent",
            })}
          >
            <span>Shortlist</span>
            {shortlistCount > 0 && (
              <span
                className="tabular"
                style={{ fontSize: 11, fontWeight: 700, color: "var(--color-text-tertiary)" }}
              >
                {shortlistCount}
              </span>
            )}
          </NavLink>
        </nav>

        <div className="app-sidebar-foot" style={{ marginTop: "auto", paddingTop: "var(--space-5)" }}>
          <NavLink
            to="/data-coverage"
            style={({ isActive }) => ({
              fontSize: 11,
              fontWeight: 600,
              color: isActive ? "var(--color-text-secondary)" : "var(--color-text-tertiary)",
            })}
          >
            Data coverage
          </NavLink>
          <div className="app-tagline" style={{ fontSize: 11, color: "var(--color-text-tertiary)", lineHeight: 1.6, marginTop: 8 }}>
            Professional goalkeeper
            <br />
            scouting intelligence.
          </div>
        </div>
      </aside>

      <main style={{ flex: 1, minWidth: 0 }}>
        <div className="app-main-inner">{children}</div>
      </main>
    </div>
  );
}

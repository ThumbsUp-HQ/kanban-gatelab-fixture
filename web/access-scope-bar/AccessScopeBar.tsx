import React, { useState } from "react";
import "./access-scope-bar.css";

export interface ScopeSummary {
  users: number;
  groups: number;
  agents: number;
  inheritedFrom: string;
}

export interface AccessScopeBarProps {
  issueKey: string;
  theme?: "light" | "dark";
  scope: ScopeSummary;
  onFilterChange?: (activeFilter: string) => void;
  onOpenShareModal?: () => void;
}

export const SCOPE_FILTERS = [
  { id: "all", label: "All Principals" },
  { id: "users", label: "Users" },
  { id: "groups", label: "Groups" },
  { id: "agents", label: "Agents" },
] as const;

export function formatScopeAnnouncement(filterId: string, scope: ScopeSummary): string {
  if (filterId === "users") {
    return `Showing ${scope.users} direct user grants`;
  }
  if (filterId === "groups") {
    return `Showing ${scope.groups} group grants`;
  }
  if (filterId === "agents") {
    return `Showing ${scope.agents} agent grants`;
  }
  return `Showing all scope grants (${scope.users} users, ${scope.groups} groups, ${scope.agents} agents)`;
}

export function AccessScopeBar({
  issueKey,
  theme = "light",
  scope,
  onFilterChange,
  onOpenShareModal,
}: AccessScopeBarProps) {
  const [activeFilter, setActiveFilter] = useState<string>("all");

  const handleSelect = (filterId: string) => {
    setActiveFilter(filterId);
    if (onFilterChange) {
      onFilterChange(filterId);
    }
  };

  return (
    <section
      className="access-scope-card"
      data-theme={theme}
      aria-label={`Access scope for ${issueKey}`}
    >
      <header className="access-scope-header">
        <div className="access-scope-title-group">
          <span className="access-scope-eyebrow">{issueKey}</span>
          <h2 className="access-scope-title">Issue Access &amp; Visibility</h2>
        </div>
        <button
          type="button"
          className="share-action-btn"
          onClick={onOpenShareModal}
        >
          + Share
        </button>
      </header>

      <div className="access-scope-pills" role="group" aria-label="Scope filters">
        <button
          type="button"
          className={`scope-pill ${activeFilter === "users" ? "is-active" : ""}`}
          onClick={() => handleSelect("users")}
        >
          Users ({scope.users})
        </button>
        <button
          type="button"
          className={`scope-pill ${activeFilter === "groups" ? "is-active" : ""}`}
          onClick={() => handleSelect("groups")}
        >
          Groups ({scope.groups})
        </button>
        <button
          type="button"
          className={`scope-pill scope-pill-muted ${activeFilter === "agents" ? "is-active" : ""}`}
          onClick={() => handleSelect("agents")}
        >
          Agents ({scope.agents})
        </button>
        <span className="scope-pill scope-pill-inherited">
          Inherited: {scope.inheritedFrom}
        </span>
      </div>

      <div className="access-scope-status">
        {formatScopeAnnouncement(activeFilter, scope)}
      </div>
    </section>
  );
}

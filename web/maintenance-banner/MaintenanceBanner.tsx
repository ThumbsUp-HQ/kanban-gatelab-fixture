import React, { useState } from "react";
import "./maintenance-banner.css";

export interface MaintenanceBannerProps {
  theme?: "light" | "dark";
  scheduleWindow: string;
  digestSha256: string;
  statusUrl: string;
  message?: string;
  onAcknowledge?: () => void;
  onDismiss?: () => void;
}

export function sanitizeStatusUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim();
  if (trimmed.startsWith("/")) {
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.toString();
    }
  } catch {
    // Fall through to safe anchor
  }
  return "#status";
}

export function MaintenanceBanner({
  theme = "light",
  scheduleWindow,
  digestSha256,
  statusUrl,
  message = "Database schema migration and read-only snapshot window scheduled.",
  onAcknowledge,
  onDismiss,
}: MaintenanceBannerProps) {
  const [acknowledged, setAcknowledged] = useState<boolean>(false);
  const [dismissed, setDismissed] = useState<boolean>(false);

  if (dismissed) {
    return null;
  }

  const safeStatusUrl = sanitizeStatusUrl(statusUrl);
  const shortDigest = digestSha256.slice(0, 12);

  const handleAcknowledge = () => {
    setAcknowledged(true);
    if (onAcknowledge) {
      onAcknowledge();
    }
  };

  const handleDismiss = () => {
    setDismissed(true);
    if (onDismiss) {
      onDismiss();
    }
  };

  return (
    <div className="maintenance-shell" data-theme={theme}>
      <section
        className="maintenance-banner"
        role="region"
        aria-live="polite"
        aria-label="Scheduled Maintenance and Read-Only Window"
      >
        <div className="maintenance-content">
          <div className="maintenance-meta-row">
            <span className="maintenance-eyebrow">Scheduled Maintenance</span>
            <span className="maintenance-schedule-pill">{scheduleWindow}</span>
            {acknowledged ? (
              <span className="maintenance-ack-pill">Acknowledged</span>
            ) : null}
          </div>
          <p className="maintenance-message">{message}</p>
          <a
            className="maintenance-status-link"
            href={safeStatusUrl}
            title={digestSha256}
            rel="noopener noreferrer"
          >
            Integrity SHA-256: {shortDigest}... (View Status)
          </a>
        </div>

        <div className="maintenance-actions">
          <button
            type="button"
            className="maintenance-btn maintenance-btn-primary"
            onClick={handleAcknowledge}
            aria-pressed={acknowledged}
          >
            {acknowledged ? "Acknowledged" : "Acknowledge"}
          </button>
          <button
            type="button"
            className="maintenance-btn maintenance-btn-secondary"
            onClick={handleDismiss}
          >
            Dismiss
          </button>
        </div>
      </section>
    </div>
  );
}

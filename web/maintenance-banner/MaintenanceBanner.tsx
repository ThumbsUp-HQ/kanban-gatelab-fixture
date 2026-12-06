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

const HEX_DIGEST_RE = /^[a-fA-F0-9]{12,64}$/;

export function normalizeDigestSha256(rawDigest: string): string {
  const trimmed = rawDigest.trim().toLowerCase();
  if (HEX_DIGEST_RE.test(trimmed)) {
    return trimmed;
  }
  return "000000000000";
}

export function sanitizeStatusUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim();
  if (
    trimmed.startsWith("/") &&
    !trimmed.startsWith("//") &&
    !trimmed.startsWith("/\\")
  ) {
    for (let i = 0; i < trimmed.length; i += 1) {
      const code = trimmed.charCodeAt(i);
      if (code <= 0x1f || code === 0x7f) {
        return "#status";
      }
    }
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
  const normalizedDigest = normalizeDigestSha256(digestSha256);
  const shortDigest = normalizedDigest.slice(0, 12);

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
            title={normalizedDigest}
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

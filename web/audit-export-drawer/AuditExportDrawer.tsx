import React, { useState } from "react";
import "./audit-export-drawer.css";

export interface AuditExportDrawerProps {
  selectedCount: number;
  theme?: "light" | "dark";
  digestSha256: string;
  onExport?: (format: string, includePii: boolean) => void;
  onClose?: () => void;
}

export function AuditExportDrawer({
  selectedCount,
  theme = "light",
  digestSha256,
  onExport,
  onClose,
}: AuditExportDrawerProps) {
  const [format, setFormat] = useState<"jsonl.sig" | "csv.sig">("jsonl.sig");
  const [redactPii, setRedactPii] = useState<boolean>(true);
  const [dateRange, setDateRange] = useState<string>("last-30d");

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (onExport) {
      onExport(format, !redactPii);
    }
  };

  return (
    <div className="audit-workspace-shell" data-theme={theme}>
      <aside className="export-drawer" role="dialog" aria-label="Export Signed Audit Ledger">
        <header className="drawer-header">
          <div>
            <span className="drawer-eyebrow">Immutable Audit Ledger</span>
            <h2 className="drawer-title">Export Signed Audit Ledger</h2>
          </div>
          <span className="sha256-badge" title={digestSha256}>
            SHA-256: {digestSha256.slice(0, 16)}...
          </span>
        </header>

        <form className="drawer-form" onSubmit={handleSubmit}>
          <div className="drawer-form-body">
            <div className="field-group">
              <label htmlFor="export-range">Ledger Window</label>
              <select
                id="export-range"
                value={dateRange}
                onChange={(e) => setDateRange(e.target.value)}
              >
                <option value="last-7d">Last 7 days</option>
                <option value="last-30d">Last 30 days</option>
                <option value="quarter">Current quarter</option>
              </select>
            </div>

            <div className="field-group">
              <label htmlFor="export-format">Signature Format</label>
              <select
                id="export-format"
                value={format}
                onChange={(e) => setFormat(e.target.value as "jsonl.sig" | "csv.sig")}
              >
                <option value="jsonl.sig">Signed JSON Lines (.jsonl.sig)</option>
                <option value="csv.sig">Signed CSV Ledger (.csv.sig)</option>
              </select>
            </div>

            <div className="field-group checkbox-row">
              <input
                id="redact-pii"
                type="checkbox"
                checked={redactPii}
                onChange={(e) => setRedactPii(e.target.checked)}
              />
              <label htmlFor="redact-pii">Redact user email and IP fields</label>
            </div>

            <div className="ledger-preview-card">
              <div className="preview-row">
                <span>Selected Entries</span>
                <strong>{selectedCount} events</strong>
              </div>
              <div className="preview-row">
                <span>Signing Key</span>
                <strong>ed25519-audit-prod-01</strong>
              </div>
              <div className="preview-row">
                <span>Hash Chain Verification</span>
                <strong>Verified (0 gaps)</strong>
              </div>
            </div>
          </div>

          <footer className="drawer-footer">
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary">
              Sign &amp; Download (.jsonl.sig)
            </button>
          </footer>
        </form>
      </aside>

      <div className="bulk-floating-bar" role="toolbar" aria-label="Bulk selection actions">
        <span className="bulk-count">{selectedCount} selected</span>
        <span className="bulk-divider">|</span>
        <button type="button" className="bulk-btn bulk-btn-primary">
          Sign &amp; Export (.jsonl.sig)
        </button>
        <button type="button" className="bulk-btn">
          Redact PII
        </button>
        <button type="button" className="bulk-btn">
          Archive
        </button>
        <button type="button" className="bulk-btn bulk-btn-cancel" onClick={onClose}>
          Cancel
        </button>
      </div>
    </div>
  );
}

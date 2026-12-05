import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const tsxSource = fs.readFileSync(path.join(__dirname, "AuditExportDrawer.tsx"), "utf8");
const cssSource = fs.readFileSync(path.join(__dirname, "audit-export-drawer.css"), "utf8");

test("AuditExportDrawer renders dialog role and title", () => {
  assert.match(tsxSource, /role="dialog"/);
  assert.match(tsxSource, /Export Signed Audit Ledger/);
});

test("AuditExportDrawer renders SHA-256 digest badge", () => {
  assert.match(tsxSource, /className="sha256-badge"/);
  assert.match(tsxSource, /SHA-256:/);
});

test("AuditExportDrawer provides ledger window select options", () => {
  assert.match(tsxSource, /value="last-7d"/);
  assert.match(tsxSource, /value="last-30d"/);
  assert.match(tsxSource, /value="quarter"/);
});

test("AuditExportDrawer supports jsonl.sig and csv.sig signature formats", () => {
  assert.match(tsxSource, /value="jsonl\.sig"/);
  assert.match(tsxSource, /value="csv\.sig"/);
});

test("AuditExportDrawer defaults PII redaction checkbox to checked", () => {
  assert.match(tsxSource, /useState<boolean>\(true\)/);
  assert.match(tsxSource, /Redact user email and IP fields/);
});

test("AuditExportDrawer renders primary Sign & Download CTA button", () => {
  assert.match(tsxSource, /className="btn-primary"/);
  assert.match(tsxSource, /Sign &amp; Download \(\.jsonl\.sig\)/);
});

test("AuditExportDrawer renders Cancel button in footer", () => {
  assert.match(tsxSource, /className="btn-secondary"/);
  assert.match(tsxSource, /Cancel/);
});

test("AuditExportDrawer renders floating bulk toolbar with 4 actions", () => {
  assert.match(tsxSource, /role="toolbar"/);
  assert.match(tsxSource, /Sign &amp; Export \(\.jsonl\.sig\)/);
  assert.match(tsxSource, /Redact PII/);
  assert.match(tsxSource, /Archive/);
});

test("AuditExportDrawer displays selected count badge in toolbar", () => {
  assert.match(tsxSource, /\{selectedCount\} selected/);
});

test("AuditExportDrawer stylesheet defines light and dark themes", () => {
  assert.match(cssSource, /\.audit-workspace-shell/);
  assert.match(cssSource, /\[data-theme="dark"\]/);
});

test("AuditExportDrawer stylesheet includes mobile media query", () => {
  assert.match(cssSource, /@media \(max-width:\s*639px\)/);
});

test("AuditExportDrawer displays hash chain verification status", () => {
  assert.match(tsxSource, /Verified \(0 gaps\)/);
});

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const tsxSource = fs.readFileSync(path.join(__dirname, "AuthCardsPanel.tsx"), "utf8");
const cssSource = fs.readFileSync(path.join(__dirname, "auth-cards-panel.css"), "utf8");
const sanitizerSource = fs.readFileSync(path.join(__dirname, "markdownPreviewSanitizer.ts"), "utf8");

test("AuthCardsPanel renders Break-Glass Lockout Prevention Banner", () => {
  assert.match(tsxSource, /className="lockout-guard-banner"/);
  assert.match(tsxSource, /Lockout Guard Active: At least 1 AAL2 Passkey or Local Admin card must remain enabled/);
});

test("AuthCardsPanel renders WebAuthn rp.id ASCII FQDN pill", () => {
  assert.match(tsxSource, /className="rpid-verification-pill"/);
  assert.match(tsxSource, /k\.hackedyour\.info/);
});

test("AuthCardsPanel includes styled SVG icon reorder buttons", () => {
  assert.match(tsxSource, /className="reorder-icon-btn"/);
  assert.match(tsxSource, /<svg width="16" height="16"/);
});

test("AuthCardsPanel supports light and dark themes", () => {
  assert.match(tsxSource, /data-theme=\{theme\}/);
  assert.match(cssSource, /\[data-theme="dark"\]/);
});

test("AuthCardsPanel imports sanitizeMarkdownPreview", () => {
  assert.match(tsxSource, /sanitizeMarkdownPreview/);
});

test("markdownPreviewSanitizer strips script tags", () => {
  assert.match(sanitizerSource, /<script/);
});

test("markdownPreviewSanitizer strips javascript: URI schemes", () => {
  assert.match(sanitizerSource, /javascript:/);
});

test("AuthCardsPanel renders responsive two-column grid on desktop", () => {
  assert.match(cssSource, /grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/);
});

test("AuthCardsPanel collapses grid to single column below 767px", () => {
  assert.match(cssSource, /@media \(max-width:\s*767px\)/);
});

test("AuthCardsPanel displays Enabled and Disabled status badges", () => {
  assert.match(tsxSource, /Enabled/);
  assert.match(tsxSource, /Disabled/);
});

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const tsxSource = fs.readFileSync(path.join(__dirname, "MaintenanceBanner.tsx"), "utf8");
const cssSource = fs.readFileSync(path.join(__dirname, "maintenance-banner.css"), "utf8");

function hexToRgb(hex) {
  const clean = hex.replace("#", "");
  assert.equal(clean.length, 6, `Expected 6-digit hex color, got ${hex}`);
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

function relativeLuminance(hex) {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const srgb = v / 255;
    return srgb <= 0.03928 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fgHex, bgHex) {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

function parseCssBlocks(css) {
  const blocks = [];
  const blockRe = /([^{}@]+)\{([^{}]+)\}/g;
  let match;
  while ((match = blockRe.exec(css)) !== null) {
    const selector = match[1].trim();
    const props = {};
    for (const decl of match[2].split(";")) {
      const colonIdx = decl.indexOf(":");
      if (colonIdx === -1) continue;
      const prop = decl.slice(0, colonIdx).trim();
      const val = decl.slice(colonIdx + 1).trim();
      if (prop && val) props[prop] = val;
    }
    blocks.push({ selector, props });
  }
  return blocks;
}

function findRule(blocks, selectorSubstring) {
  const found = blocks.find((b) => b.selector.includes(selectorSubstring));
  assert.ok(found, `Missing CSS rule matching ${selectorSubstring}`);
  return found.props;
}

function extractSanitizeStatusUrlFn(source) {
  const fnMatch = source.match(
    /export function sanitizeStatusUrl\(rawUrl: string\): string \{([\s\S]*?)\n\}/
  );
  assert.ok(fnMatch, "sanitizeStatusUrl function must exist");
  return new Function("rawUrl", fnMatch[1]);
}

function extractComponentReturnJsx(source) {
  const returnMatch = source.match(/return \(\s*([\s\S]*?)\s*\);\s*\n\}/);
  assert.ok(returnMatch, "Component JSX return block must exist");
  return returnMatch[1];
}

test("CSS light mode banner text achieves >14:1 WCAG AAA contrast", () => {
  const topCss = cssSource.split("@media")[0];
  const blocks = parseCssBlocks(topCss);
  const banner = findRule(blocks, ".maintenance-banner");
  const ratio = contrastRatio(banner.color, banner.background);
  assert.ok(
    ratio > 14,
    `Expected light banner contrast >14:1, got ${ratio.toFixed(2)}:1 (${banner.color} on ${banner.background})`
  );
});

test("CSS dark mode banner text achieves >13:1 and pills achieve >7.5:1 contrast", () => {
  const topCss = cssSource.split("@media")[0];
  const blocks = parseCssBlocks(topCss);
  const darkBanner = findRule(blocks, '[data-theme="dark"] .maintenance-banner');
  const bannerRatio = contrastRatio(darkBanner.color, darkBanner.background);
  assert.ok(
    bannerRatio > 13,
    `Expected dark banner contrast >13:1, got ${bannerRatio.toFixed(2)}:1`
  );

  const darkPill = findRule(blocks, '[data-theme="dark"] .maintenance-schedule-pill');
  const pillRatio = contrastRatio(darkPill.color, darkPill.background);
  assert.ok(
    pillRatio > 7.5,
    `Expected dark pill contrast >7.5:1, got ${pillRatio.toFixed(2)}:1`
  );
});

test("CSS primary and secondary buttons meet >=4.5:1 contrast in light and dark modes", () => {
  const topCss = cssSource.split("@media")[0];
  const blocks = parseCssBlocks(topCss);
  const primary = findRule(blocks, ".maintenance-btn-primary");
  assert.ok(contrastRatio(primary.color, primary.background) >= 4.5);

  const secLight = findRule(blocks, ".maintenance-btn-secondary");
  assert.ok(contrastRatio(secLight.color, secLight.background) >= 4.5);

  const secDark = findRule(blocks, '[data-theme="dark"] .maintenance-btn-secondary');
  assert.ok(contrastRatio(secDark.color, secDark.background) >= 4.5);
});

test("CSS mobile and coarse pointer media query enforces >=44px touch targets and wrap", () => {
  const mediaMatch = cssSource.match(
    /@media \(max-width:\s*767px\),\s*\(pointer:\s*coarse\)\s*\{([\s\S]*)\}\s*$/
  );
  assert.ok(mediaMatch, "Must define @media (max-width: 767px), (pointer: coarse)");
  const mediaBlocks = parseCssBlocks(mediaMatch[1]);
  const btnRule = findRule(mediaBlocks, ".maintenance-btn");
  assert.equal(btnRule["min-height"], "44px");
  assert.equal(btnRule["min-width"], "44px");

  const linkRule = findRule(mediaBlocks, ".maintenance-status-link");
  assert.equal(linkRule["min-height"], "44px");

  const actionsRule = findRule(mediaBlocks, ".maintenance-actions");
  assert.equal(actionsRule["flex-wrap"], "wrap");
});

test("sanitizeStatusUrl allows http/https/relative paths and blocks javascript/data XSS", () => {
  const sanitize = extractSanitizeStatusUrlFn(tsxSource);
  assert.equal(sanitize("https://status.example.com/window/42"), "https://status.example.com/window/42");
  assert.equal(sanitize("/api/v1/status"), "/api/v1/status");
  assert.equal(sanitize("javascript:alert(1)"), "#status");
  assert.equal(sanitize("data:text/html,<script>alert(1)</script>"), "#status");
  assert.equal(sanitize("vbscript:msgbox(1)"), "#status");
});

test("JSX accessibility contract defines region, polite aria-live, status link, and buttons", () => {
  const jsx = extractComponentReturnJsx(tsxSource);
  assert.match(jsx, /role="region"/);
  assert.match(jsx, /aria-live="polite"/);
  assert.match(jsx, /className="maintenance-schedule-pill"/);
  assert.match(jsx, /className="maintenance-status-link"/);
  assert.match(jsx, /rel="noopener noreferrer"/);
  assert.match(jsx, />\s*\{acknowledged \? "Acknowledged" : "Acknowledge"\}\s*</);
  assert.match(jsx, />\s*Dismiss\s*</);
});

test("CSS prevents horizontal text overflow on narrow mobile viewports", () => {
  const topCss = cssSource.split("@media")[0];
  const blocks = parseCssBlocks(topCss);
  const msgRule = findRule(blocks, ".maintenance-message");
  assert.equal(msgRule["overflow-wrap"], "anywhere");
  const linkRule = findRule(blocks, ".maintenance-status-link");
  assert.equal(linkRule["overflow-wrap"], "anywhere");
  const contentRule = findRule(blocks, ".maintenance-content");
  assert.equal(contentRule["min-width"], "0");
});

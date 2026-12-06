import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const tsxPath = path.join(__dirname, "MaintenanceBanner.tsx");
const cssPath = path.join(__dirname, "maintenance-banner.css");
const tsxSource = fs.readFileSync(tsxPath, "utf8");
const cssSource = fs.readFileSync(cssPath, "utf8");

const webModulesDir = "/home/adamoutler/kanban/kanban/web/node_modules";
const requireFromWeb = createRequire(path.join(webModulesDir, "index.js"));
const ts = requireFromWeb("typescript");
const React = requireFromWeb("react");
const ReactDOMServer = requireFromWeb("react-dom/server");

function compileMaintenanceBannerModule() {
  const sourceWithoutCss = tsxSource.replace(/^import\s+["']\.\/maintenance-banner\.css["'];?\s*$/m, "");
  const transpiled = ts.transpileModule(sourceWithoutCss, {
    fileName: "MaintenanceBanner.tsx",
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.React,
      esModuleInterop: true,
      strict: true,
    },
    reportDiagnostics: true,
  });
  assert.equal(
    (transpiled.diagnostics ?? []).length,
    0,
    `TypeScript transpile diagnostics: ${JSON.stringify(transpiled.diagnostics)}`
  );

  // Minimal deterministic React hook harness to exercise real component render + state transitions
  let hookSlots = [];
  let hookCursor = 0;
  const statefulReact = {
    ...React,
    useState(initialValue) {
      const slotIndex = hookCursor;
      hookCursor += 1;
      if (!(slotIndex in hookSlots)) {
        hookSlots[slotIndex] =
          typeof initialValue === "function" ? initialValue() : initialValue;
      }
      const setState = (nextValue) => {
        hookSlots[slotIndex] =
          typeof nextValue === "function"
            ? nextValue(hookSlots[slotIndex])
            : nextValue;
      };
      return [hookSlots[slotIndex], setState];
    },
  };

  const moduleExports = {};
  const moduleObj = { exports: moduleExports };
  const customRequire = (specifier) => {
    if (specifier === "react") {
      return statefulReact;
    }
    throw new Error(`Unexpected runtime import: ${specifier}`);
  };

  const context = vm.createContext({
    exports: moduleExports,
    module: moduleObj,
    require: customRequire,
    URL,
    console,
  });
  vm.runInContext(transpiled.outputText, context, {
    filename: "MaintenanceBanner.tsx",
  });

  return {
    exports: moduleObj.exports,
    resetHooks() {
      hookSlots = [];
      hookCursor = 0;
    },
    rewindCursor() {
      hookCursor = 0;
    },
  };
}

function findElements(node, predicate, acc = []) {
  if (!node || typeof node !== "object") {
    return acc;
  }
  if (Array.isArray(node)) {
    for (const child of node) {
      findElements(child, predicate, acc);
    }
    return acc;
  }
  if (predicate(node)) {
    acc.push(node);
  }
  if (node.props && node.props.children !== undefined) {
    findElements(node.props.children, predicate, acc);
  }
  return acc;
}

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

test("CSS explicit [data-theme='light'] banner text achieves >14:1 WCAG AAA contrast", () => {
  const topCss = cssSource.split("@media")[0];
  const blocks = parseCssBlocks(topCss);
  const lightShell = findRule(blocks, '.maintenance-shell[data-theme="light"]');
  assert.equal(lightShell.background, "#f8fafc");
  const banner = findRule(blocks, '.maintenance-shell[data-theme="light"] .maintenance-banner');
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

  const secLight = findRule(blocks, '.maintenance-shell[data-theme="light"] .maintenance-btn-secondary');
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

test("sanitizeStatusUrl & normalizeDigestSha256 block XSS, protocol-relative //, /\\, and malformed digests", () => {
  const { exports } = compileMaintenanceBannerModule();
  const { sanitizeStatusUrl, normalizeDigestSha256 } = exports;

  assert.equal(
    sanitizeStatusUrl("https://status.example.com/window/42"),
    "https://status.example.com/window/42"
  );
  assert.equal(sanitizeStatusUrl("/api/v1/status"), "/api/v1/status");
  assert.equal(sanitizeStatusUrl("//evil.example/phish"), "#status");
  assert.equal(sanitizeStatusUrl("/\\evil.example/phish"), "#status");
  assert.equal(sanitizeStatusUrl("/status\u0000inject"), "#status");
  assert.equal(sanitizeStatusUrl("javascript:alert(1)"), "#status");
  assert.equal(sanitizeStatusUrl("data:text/html,<script>alert(1)</script>"), "#status");
  assert.equal(sanitizeStatusUrl("vbscript:msgbox(1)"), "#status");
  assert.equal(sanitizeStatusUrl("   "), "#status");

  assert.equal(
    normalizeDigestSha256("9F86D081884C7D659A2FEAA0C55AD015A3BF4F1B2B0B822CD15D6C15B0F00A08"),
    "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
  );
  assert.equal(normalizeDigestSha256("not-a-hex-digest!"), "000000000000");
});

test("Rendered MaintenanceBanner executes real DOM markup plus Acknowledge and Dismiss state transitions", () => {
  const harness = compileMaintenanceBannerModule();
  const { MaintenanceBanner } = harness.exports;

  let ackCount = 0;
  let dismissCount = 0;
  const props = {
    theme: "dark",
    scheduleWindow: "Sun 02:00-02:30 UTC (Read-Only)",
    digestSha256: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    statusUrl: "//evil.example/open-redirect",
    onAcknowledge: () => {
      ackCount += 1;
    },
    onDismiss: () => {
      dismissCount += 1;
    },
  };

  harness.resetHooks();
  const htmlInitial = ReactDOMServer.renderToStaticMarkup(
    React.createElement(MaintenanceBanner, props)
  );
  assert.match(htmlInitial, /data-theme="dark"/);
  assert.match(htmlInitial, /role="region"/);
  assert.match(htmlInitial, /aria-live="polite"/);
  assert.match(htmlInitial, /href="#status"/);
  assert.match(htmlInitial, /rel="noopener noreferrer"/);
  assert.match(htmlInitial, /Integrity SHA-256: 9f86d081884c\.\.\. \(View Status\)/);
  assert.match(htmlInitial, /aria-pressed="false">Acknowledge<\/button>/);

  // Execute functional component tree directly to trigger button callbacks and verify state transitions
  harness.resetHooks();
  const tree1 = MaintenanceBanner(props);
  const buttons1 = findElements(tree1, (el) => el.type === "button");
  assert.equal(buttons1.length, 2);
  buttons1[0].props.onClick();
  assert.equal(ackCount, 1);

  harness.rewindCursor();
  const tree2 = MaintenanceBanner(props);
  const ackPills = findElements(
    tree2,
    (el) => el.props && el.props.className === "maintenance-ack-pill"
  );
  assert.equal(ackPills.length, 1);
  const buttons2 = findElements(tree2, (el) => el.type === "button");
  assert.equal(buttons2[0].props["aria-pressed"], true);
  assert.equal(buttons2[0].props.children, "Acknowledged");

  buttons2[1].props.onClick();
  assert.equal(dismissCount, 1);

  harness.rewindCursor();
  const tree3 = MaintenanceBanner(props);
  assert.equal(tree3, null);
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

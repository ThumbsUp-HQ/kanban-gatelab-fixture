import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const tsxSource = fs.readFileSync(path.join(__dirname, "AccessScopeBar.tsx"), "utf8");
const cssSource = fs.readFileSync(path.join(__dirname, "access-scope-bar.css"), "utf8");

test("AccessScopeBar renders Users, Groups, Agents, and Inherited pills", () => {
  assert.match(tsxSource, /Users \(\{scope\.users\}\)/);
  assert.match(tsxSource, /Groups \(\{scope\.groups\}\)/);
  assert.match(tsxSource, /Agents \(\{scope\.agents\}\)/);
  assert.match(tsxSource, /Inherited: \{scope\.inheritedFrom\}/);
});

test("AccessScopeBar includes + Share action button", () => {
  assert.match(tsxSource, /className="share-action-btn"/);
  assert.match(tsxSource, /\+ Share/);
});

test("AccessScopeBar supports light and dark theme attributes", () => {
  assert.match(tsxSource, /data-theme=\{theme\}/);
  assert.match(cssSource, /\[data-theme="dark"\]/);
});

test("AccessScopeBar defines desktop 44px touch target baseline", () => {
  assert.match(cssSource, /min-height:\s*44px;/);
  assert.match(cssSource, /min-width:\s*44px;/);
});

test("AccessScopeBar exports SCOPE_FILTERS constant with 4 entries", () => {
  assert.match(tsxSource, /id:\s*"all"/);
  assert.match(tsxSource, /id:\s*"users"/);
  assert.match(tsxSource, /id:\s*"groups"/);
  assert.match(tsxSource, /id:\s*"agents"/);
});

test("AccessScopeBar formats status summary text for active filters", () => {
  assert.match(tsxSource, /formatScopeAnnouncement/);
  assert.match(tsxSource, /Showing \$\{scope\.users\} direct user grants/);
});

test("AccessScopeBar applies accessible role=group on pill container", () => {
  assert.match(tsxSource, /role="group"/);
  assert.match(tsxSource, /aria-label="Scope filters"/);
});

test("AccessScopeBar stylesheet defines responsive mobile breakpoint", () => {
  assert.match(cssSource, /@media \(max-width:\s*639px\)/);
});

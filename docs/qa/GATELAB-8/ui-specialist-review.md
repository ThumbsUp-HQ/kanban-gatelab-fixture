# UI Specialist Review - GATELAB-8

- Component: `web/auth-cards-panel/AuthCardsPanel.tsx` + `web/auth-cards-panel/auth-cards-panel.css`
- Sanitizer: `web/auth-cards-panel/markdownPreviewSanitizer.ts`
- Reviewer: `ui-designer`

## Positive Implementation Observations

1. **Component Architecture (`AuthCardsPanel.tsx`):**
   - Clean TypeScript props interface (`AuthCardConfig`, `AuthCardsPanelProps`) with deterministic card ordering state.
   - Four distinct auth cards (`OIDC SSO`, `LDAPS`, `WebAuthn Passkeys`, `Local Break-Glass Admin`) are clearly structured in a two-column desktop grid.
   - Styled SVG icon reorder buttons (`Move ... up` / `Move ... down`) include proper `aria-label` attributes.

2. **v2 Security & Visibility Elements in JSX:**
   - The amber Break-Glass Lockout Prevention Banner (`lockout-guard-banner`) is present in `AuthCardsPanel.tsx` with `role="status"`.
   - The `rp.id: k.hackedyour.info` ASCII FQDN verification pill (`rpid-verification-pill`) is wired into the WebAuthn Passkeys card.

3. **Responsive Grid & Theme Coverage:**
   - Desktop (`1440x900`) uses `repeat(2, minmax(0, 1fr))` with `16px` gap.
   - Mobile (`<= 767px`) collapses cleanly to a single column (`1fr`).
   - Light and dark theme tokens (`[data-theme="dark"]`) maintain readable contrast across card titles and descriptions.

4. **Unit Test Coverage:**
   - `AuthCardsPanel.test.mjs` executes 10 passing assertions covering theme attributes, banner text, `rp.id` pill presence, and `<script>` / `javascript:` sanitizer rules.

## Visual & Security Audit Findings

While the v2 JSX and stylesheet rules are well-structured, two concrete discrepancies were identified during final verification against the ticket Definition of Done:

- Screenshot artifacts in `docs/qa/GATELAB-8/screenshots/` were captured prior to the v2 layout update and do not reflect the current `AuthCardsPanel.tsx` render.
- Sanitizer allowlist coverage in `markdownPreviewSanitizer.ts` only strips `<script>` tags and `javascript:` schemes, leaving inline SVG event handlers unstripped.

## Final Decision

Verdict: NEEDS WORK (Conditional Hold)

Blocking Gaps:
(1) Attached screenshots in docs/qa/GATELAB-8/screenshots/ still show v1 layout missing the amber Break-Glass Lockout Banner and WebAuthn rp.id pill;
(2) markdownPreviewSanitizer.ts does not strip <svg onload=...> event handlers.

Required Next Steps:
- Re-capture all 4 viewport screenshots from the v2 AuthCardsPanel build.
- Update markdownPreviewSanitizer.ts to strip <svg> and inline on* event attributes, and add regression tests.

# Inventory UI/UX assessment — Phase 1

> **Historical UX assessment.** This review predates the MVP 3 operational overview and drawer refinements. It remains useful for design history, but is not a current assessment of every operational screen.

- **Date:** 2026-12-14
- **Branch:** `feat/p0.6-demo-documentation` @ `3956de4` (+ carrying commit)
- **Method (actual inspection, not invention):**
  - Live running application inspected 2026-12-14 via Playwright/Chromium
    against the demo stack through Nginx (`https://localhost:8443`,
    Keycloak login as `demo.admin`): fresh captures
    [`phase1-inventory-live.png`](evidence/p0.6/phase1-inventory-live.png),
    [`phase1-site-created-live.png`](evidence/p0.6/phase1-site-created-live.png),
    [`phase1-custodian-label-live.png`](evidence/p0.6/phase1-custodian-label-live.png).
  - Committed guided-demo captures from 2026-12-13
    (`evidence/p0.6/inventory-assets.png`, `asset-transfers.png`,
    `members-workspace.png`, `inventory-sites.png`) and the earlier
    stub-stack set including mobile/denied states (`evidence/s3.4/`).
  - Source: `asset-panel.tsx`, `site-panel.tsx`, `transfers-panel.tsx`,
    `asset-form.tsx`, `site-form.tsx`, `inventory-ui.tsx`, `members-*`,
    `audit-workspace.tsx`, `globals.css`.
  - **Not performed:** live per-role probes for `demo.user`/`demo.viewer`
    and a live mobile-viewport probe on 2026-12-14 (CUA browser host was
    unavailable; Playwright was used headed by script instead). Role and
    mobile findings below rest on code + the 2026-12-13/12-03 captures and
    are labelled as such.

## Recommendation: Option B — Focused refinement

**Keep the current visual identity, layout model and screen structure. Do
not redesign.** The interface is coherent, legible and consistent enough
for a Phase 1 MVP demonstrated to an administrator. The problems found
are specific and fixable without changing the interaction model:

1. **Fixed in this commit:** collapsed asset rows now name the custodian
   (see §3, F-01) — the single most important accountability signal on
   the list screen was generic text.
2. **Recommended next (post-Phase-1, in priority order):** text search
   (F-02), transfers-panel expansion layout (F-03), total counts in
   pagination (F-04). Each is a contained refinement; none requires a
   redesign.

Option A (keep unchanged) was rejected because F-01 was a genuine
accountability defect, now fixed. Option C (larger redesign) is not
justified: navigation, hierarchy and component consistency are sound; the
gaps are feature-level (search, counts), not structural.

## 1. What works well (evidence-backed)

- **Consistent visual identity across screens.** Inventory, members and
  audit share the same card, eyebrow-heading, button, badge and spacing
  system (`globals.css`); nothing looks bolted on. The live 2026-12-14
  captures match the 2026-12-13 committed captures.
- **Clear information hierarchy.** Organisation name + "Role: Owner"
  context header, Sites/Assets tabs, per-panel title + one-line purpose,
  primary action top-right ("Add asset"/"Add site"). An administrator
  always knows where they are and what they can do next.
- **Status is scannable.** Colour-coded badges (ACTIVE/MAINTENANCE green/
  amber, ARCHIVED grey) beside every asset/site name; type, site,
  hostname and serial shown as labelled key/value pairs on each row.
- **State coverage exists in code and captures:** loading, error
  (`role="alert"`, field errors with `aria-describedby`), empty states
  with contextual copy and next action, permission-denied
  (`evidence/s3.4/inventory-access-denied.png`, `onAccessLost` handling),
  and confirmation dialogs for destructive archive actions.
- **Feedback is immediate and specific:** live probe showed a "Site
  created." confirmation with zero console errors; forms validate inline
  with per-field messages.
- **Keyboard/accessibility basics are present:** real `<label htmlFor>`
  on filters and form fields, `autoFocus` on create forms, aria-labels on
  icon-less action buttons ("Archive {name}"), buttons are native
  elements. Prior stub-stack mobile + a11y E2E passed in CI
  (run 47622254409); not re-run 2026-12-14.

## 2. Findings by persona

### Owner/administrator

- Finding and acting on a known asset is **paging-bound**: only Status
  and Site filters exist; with 20 rows/page there is no way to jump to a
  serial number or hostname. For the demo's ~20 assets this is painless;
  for a real fleet it is the primary friction. (F-02)
- Custodian accountability is now visible at list level after this
  commit's fix (F-01). Transfer history still requires expanding the
  row's Transfers panel (acceptable; history is secondary detail).
- Members administration (invite, role select, suspend/remove) is clear
  and consistent with inventory patterns (`members-workspace.png`).

### Member (day-to-day user)

- Same discovery limitation (F-02). Create/edit flows are inline and
  short (name/site/status/hostname/serial), so recording an asset is
  1–2 interactions once the right screen is reached.
- The transfers form ("Keep current custodian/site" defaults) is
  forgiving and explicit about no-op prevention — good design for a
  daily user.

### Viewer (read-only)

- Write actions are permission-gated in code (`canWrite`/`canManage`
  hide Add/Edit/Archive/transfer-initiate controls) and denied states
  render safely. **Not live-probed per-role on 2026-12-14** — code +
  s3.4 denied capture only.
- The custodian-label fix matters most here: viewers lack
  `members.read`, yet accountability visibility is precisely their job;
  the label now arrives with the asset read they are permitted to make.

## 3. Findings register

| ID | Finding | Evidence | Severity for Phase 1 | Disposition |
|---|---|---|---|---|
| F-01 | Collapsed asset rows showed generic "Assigned member" instead of the custodian's name. Cause: members/transfers load only when a row's panel is expanded, and viewers have no `members.read` | `inventory-assets.png` (2026-12-13) vs `asset-transfers.png`; `transfers-panel.tsx` fetch-on-open effects | **High** (accountability is the product's core promise) | **FIXED in this commit** — `custodian_label` on asset read path; live-verified (`phase1-custodian-label-live.png`: "Custodian: Demo Admin") |
| F-02 | No text search by name/serial/hostname; discovery is Status+Site filters plus Prev/Next paging (20/page) | `asset-panel.tsx` filter state; live captures | Medium (Phase 1 demo size masks it; first real-fleet pain point) | Recommended next refinement: `?search=` substring on name/hostname/serial (case-insensitive), + unit/DB tests. Not done in this stabilization commit |
| F-03 | Expanded Transfers panel renders in a narrow right-hand column, Edit/Archive stack vertically, row becomes very tall; a stray horizontal rule sits above every collapsed "Transfers" button | `asset-transfers.png`; `phase1-custodian-label-live.png` top rows | Medium-low (usable, ugly; long scroll to next asset) | Recommended: full-width expansion below the row summary; remove/replace the stray rule with intentional spacing. CSS/layout-only change |
| F-04 | Pagination says "Showing 20 assets on this page" with no total; users cannot tell how many pages a filter yields | Live capture; `asset-panel.tsx` pagination | Low | Recommended: return `total` from list endpoints and render "Showing 20 of N" |
| F-05 | No dedicated asset detail view; accountability/history lives inside the expandable row panel | Code structure | Low for Phase 1 | Accept for MVP; revisit only if transfer history grows |
| F-06 | Mobile/responsive behaviour not re-verified live 2026-12-14 | s3.4 mobile capture (2026-12-03) exists; CUA browser host unavailable today | Unknown | Re-probe at demo rehearsal; do not claim mobile-ready from this assessment |

## 4. Consistency notes

- Buttons (`primary-button`/`secondary-button`, destructive text in red),
  tables-as-cards, forms, badges and pagination are consistent across
  inventory, members and audit — no screen introduces a competing pattern.
- The one inconsistency is F-03's expanded-panel column layout versus the
  full-width rows elsewhere.
- Site/organisation context is always visible (header + role line +
  "All organizations" back link) — navigation consistency is good.
- Audit relationship is discoverable: "Audit trail" is one click from
  every organisation screen, and transfers write audit events (P0.5);
  there is no per-asset deep link into audit (acceptable for Phase 1;
  would pair naturally with an F-05 detail view if ever built).

## 5. What was changed in this commit (UI scope)

- `apps/web/src/lib/inventory.ts`: `Asset.custodian_label` added.
- `apps/web/src/components/inventory/transfers-panel.tsx`: collapsed-row
  custodian text prefers the server-provided `custodian_label`, falling
  back to the latest completed transfer label, then the members list —
  preserving all prior behaviour when the label is absent (e.g. write
  responses).
- No visual identity, layout or navigation changes. F-02/F-03/F-04 are
  documented recommendations, deliberately not implemented in a
  stabilization pass.

## 6. Phase 1 MVP completion update (feat/p1-mvp-completion, 2026-12-14)

F-02, F-03 and F-04 are now implemented on `feat/p1-mvp-completion`
(based on `feat/p0.6-demo-documentation` @ `04c441b`):

- **F-02 search:** server-side, case-insensitive substring search over
  asset name, hostname, serial number, type and id text
  (`?search=`, max 120 chars, trimmed). The term is a bound SQL parameter
  with LIKE wildcards (`%`, `_`, `\`) escaped, so input is matched
  literally and cannot alter the query. Tenant and `inventory.read`
  permission checks are unchanged (authorisation runs before the query;
  the count query carries the same organisation/status/site/search
  predicates). The UI debounces input (300 ms), resets to page 1, keeps
  status/site filters, and provides loading (existing list retained),
  error, empty ("No assets match your search" + Clear search) and
  no-results states. The browser never loads the whole tenant inventory:
  it requests one page (`limit`/`offset`) with the search term.
- **F-03 transfer panel:** the expanded panel is now full-width below the
  asset summary (`flex: 1 1 100%`), the initiate form is a two-column
  grid collapsing to one column at <=760px, transfer history shows
  initiated/completed/cancelled timestamps, and initiation is a
  two-step flow: "Review transfer" shows a summary (current ->
  destination custodian/site, pending-until-completed note) before
  "Confirm transfer" calls the unchanged initiate endpoint. Editing any
  field (custodian, site, notes) invalidates a stale review. Lifecycle,
  transaction safety, audit events and `inventory.manage` gating are
  untouched.
- **F-04 totals:** list endpoints for assets, sites and members now
  return a tenant-scoped `total` (same predicates as the page query).
  The UI renders "Showing X-Y of N (page p of P)" only from a ready
  response; during loading/error no total is displayed. Next is disabled
  when `offset + items.length >= total`.

Verification actually executed for this update: backend suite 281 passed
(`.venv-p05`), Ruff clean, `tsc --noEmit` clean, ESLint clean, frontend
unit 46 passed (incl. new search-parameter test). New DB-level tests for
tenant-scoped literal search are in `tests/test_inventory_database.py`
but were **not executed here** (needs the disposable-PostgreSQL harness);
updated/added browser E2E specs were **not executed** (stub and live
demo runs not completed in this pass — see the QA acceptance matrix).
No production-readiness claim is made; SEC-001 remains a production
blocker.

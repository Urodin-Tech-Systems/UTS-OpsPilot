# OpsPilot manual test guide (live demo stack)

Sequential browser test procedure for the developer to execute against the
running local demo stack. Work through the sections **in order** — later
tests depend on state created by earlier ones. Do not pre-mark any test as
passed: record observations in [section G](#g-results-recording) only after
you have run each test yourself.

Companion documents: [Demo environment](DEMO-ENVIRONMENT.md) (stack topology
and commands), [Guided demo walkthrough](GUIDED-DEMO.md) (the narrated
product story these tests exercise), and the
[route-to-permission register](../quality/ROUTE-PERMISSION-REGISTER.md)
(authoritative permission matrix).

## A. Test environment

| Item | Detail |
|---|---|
| Application URL | <https://localhost:8443> (Nginx HTTPS → web → API → PostgreSQL) |
| Certificate warning | Expected: the local demo uses a self-signed certificate. Accept/proceed once for `localhost` in your browser profile. Never enter real credentials on this stack. |
| Keycloak (sign-in) | <http://localhost:8081/realms/opspilot-demo> — the browser is redirected here to sign in; you do not normally open it directly. |
| Supported browser | Current desktop Chromium-based browser (Chrome/Edge) or Firefox. Record browser name/version in your results notes (section G). |
| Data | **Synthetic demo data only.** One seeded organisation, `UTS Demo Organisation`. Anything you create here is disposable demo state; do not paste real customer data, tokens, cookies or secrets into screenshots or defect notes. |

Verified stack snapshot when this guide was prepared (2026-12-13):

```sh
bash scripts/demo/demo.sh status   # api, db, keycloak, web: healthy; nginx: up
bash scripts/demo/demo.sh health   # OK keycloak, OK nginx, OK api-ready, OK web
# Database: latest migration 0011_asset_transfers; seeded counts:
# organisations=1, organisation_members=5, sites=3, assets=25,
# asset_transfers=8, audit_events=44 (counts grow as you test — see section E)
```

If the stack is not running, start it from Git Bash (Windows) or any POSIX
shell — this preserves existing volumes and demo data:

```sh
bash scripts/demo/demo.sh up
bash scripts/demo/demo.sh health
```

### Recovering from an ordinary application error (without destroying data)

1. Note the exact on-screen message, the page you were on, and the time.
   Check the browser console (section F) and record any error there.
2. Refresh the page once. If the symptom persists, sign out and sign back
   in — sessions and the tenant context are re-derived server-side.
3. If pages will not load at all, run `bash scripts/demo/demo.sh health`
   and inspect logs with
   `docker compose --env-file .env.demo --profile demo logs --tail=50 api web`.
4. Re-running `bash scripts/demo/demo.sh up` is the supported restart: it
   rebuilds/recreates containers and re-applies any pending migrations
   **without deleting volumes**.
5. **Never** run `bash scripts/demo/demo.sh reset` or
   `docker compose down -v` during manual testing — both destroy the demo
   database. `down` (without `-v`) stops the stack and keeps data.

## B. Owner workflow

Sign in as the owner account (see the final section, H). Expected identity
throughout: **Demo Admin**, role **Owner**, organisation
**UTS Demo Organisation**.

### OWN-01 — Sign in and open the demo organisation

- **Steps:** Open <https://localhost:8443>, accept the certificate warning,
  choose **Continue to sign in**, sign in at Keycloak as the owner, and open
  **UTS Demo Organisation** from **Your organizations**.
- **Expected:** You return to the app signed in as Demo Admin (Owner) with
  the demo organisation listed; its workspace opens without error.
- **If it fails:** Record where the flow stopped (home page, Keycloak form,
  redirect back) and any message/console error. Do not try alternate URLs
  or credentials repeatedly — report the exact step.

### OWN-02 — Inspect sites and assets

- **Steps:** Open **Inventory**. View the **Sites** tab (Demo HQ, Lilongwe
  Office, Primary Data Centre). Switch to **Assets**; page through the
  seeded assets (20 on page 1, 5 on page 2 — 25 total), and try a status or
  site filter.
- **Expected:** 3 sites and 25 assets from this organisation only; filters
  and paging update the list.
- **If it fails:** Record the tab/filter used, the count actually shown,
  and any message. Screenshot with the filter visible.
- **Reference captures (same seeded data):**
  [sites](../quality/evidence/p0.6/inventory-sites.png) ·
  [assets](../quality/evidence/p0.6/inventory-assets.png)

### OWN-03 — Change a member role and verify it

- **Steps:** Open **Members**. For **Demo User**, use the
  **Role for Demo User** control to change Member → Viewer (**Change
  role**), observe the result, then change it back Viewer → Member.
  (Reverting matters: section C assumes Demo User is a Member.)
- **Expected:** Each change applies immediately (role label updates, no
  error) and updates the audit trail (section E). You cannot change your
  own membership, and the last active owner cannot be demoted — this UI
  should not offer those either.
- **If it fails:** Record the role shown before/after and any message.
  Note whether the change stuck after a page refresh.
- **Reference capture:**
  [members workspace](../quality/evidence/p0.6/members-workspace.png)

### OWN-04 — Create an invitation and verify the unlinked state

- **Steps:** In **Members**, choose **Invite member**, enter identity
  subject `demo-invitee-manual`, email
  `demo.invitee.manual@demo.invalid`, display name `Demo Invitee Manual`,
  role Viewer, and confirm (**Send invitation**).
- **Expected:** A new row appears with status **INVITED** and sign-in
  account **Not linked yet**; the member count increases by one. No email
  is sent and nothing is "accepted" — an invitation only records an
  `invited`, unlinked membership (linking is an operator provisioning
  action, by design).
- **If it fails:** Record the values submitted and the exact validation or
  error message shown. Try once more with a different subject only if the
  first attempt clearly failed validation.

### OWN-05 — Initiate an asset transfer

- **Steps:** Back in **Inventory → Assets**, choose one active asset you can
  identify (note its current custodian and site), open its **Transfers**,
  pick a **New custodian** (another active demo member) and optionally a
  **New site**, add a note such as `Manual test transfer`, and choose
  **Initiate transfer**.
- **Expected:** The transfer appears as **pending** with from/to custodian
  and site snapshots; the asset itself is not yet updated. Only one
  pending transfer per asset is allowed.
- **If it fails:** Record the asset, the values chosen, and any message
  (e.g. no-change or already-pending rejections are correct behaviour —
  note them as such, not as defects).

### OWN-06 — Complete the transfer and verify custodian/site

- **Steps:** On the pending transfer from OWN-05, choose
  **Complete transfer**. Return to the asset in the Assets list and in its
  Transfers history.
- **Expected:** The asset now shows the new custodian (and new site, if
  changed); the transfer shows as **completed** with initiator/completer
  names. Completion re-validates the destination — both people must still
  be active members of this organisation.
- **If it fails:** Record the asset label before/after, the transfer
  status shown, and any message.
- **Reference capture:**
  [asset transfers](../quality/evidence/p0.6/asset-transfers.png)

### OWN-07 — Open the audit dashboard, filter, and export CSV

- **Steps:** Open **Audit trail**. Check the summary (total events,
  last-24h/7d/30d activity, top actions/resources/actors). In the
  **Action** filter enter `member.updated`, choose **Apply filters**, and
  confirm the list contains only matching events, newest first — including
  the role changes from OWN-03. Clear or broaden the filter and confirm
  `asset.transfer.initiated` / `asset.transfer.completed` events from
  OWN-05/06 appear. Choose **Export CSV**.
- **Expected:** Summary counts reflect demo activity including your just-run
  tests; the filtered list matches the filter; the download is
  `opspilot-audit-export.csv` with header
  `occurred_at,action,actor_label,actor_member_id,entity_type,entity_id,request_id,details`
  and rows matching the on-screen filter (capped at 1,000 rows).
- **If it fails:** Record the filter used, counts shown, filename/header
  actually received, and whether row count matches the screen.
- **Reference captures:**
  [audit dashboard](../quality/evidence/p0.6/audit-dashboard.png) ·
  [audit filtered](../quality/evidence/p0.6/audit-filtered.png)

## C. Member workflow

Sign out, then sign in as the member account (final section, H) — **Demo
User**, role **Member**. Permission boundary (server-enforced, see the
[route-to-permission register](../quality/ROUTE-PERMISSION-REGISTER.md)):
`inventory.read` + `inventory.write` (plus organisation/operations read),
but **no** `inventory.manage`, `members.*`, `audit.read`, or
`organisation.manage`.

### MEM-01 — Read inventory and transfer history

- **Steps:** Open the demo organisation → **Inventory**; view sites and
  assets, including the asset transferred in OWN-06 and its transfer
  history.
- **Expected:** Same inventory data as the owner, including completed
  transfer history; **no** initiate/complete/cancel controls on transfers.
- **If it fails:** Record which data/control differs from the owner view.

### MEM-02 — Permitted write: create/edit an asset

- **Steps:** Create a clearly-named test asset (e.g. name prefix
  `ManualTest-`) on an active site, or edit an asset field and revert it.
- **Expected:** The write succeeds (member has `inventory.write`).
- **If it fails:** Record the form values and exact message. Note: a
  member cannot archive (`inventory.manage` is owner/admin), so if you
  created a test asset, leave it named `ManualTest-…` for owner cleanup
  and say so in your notes.

### MEM-03 — Denied management areas

- **Steps:** Open **Members** and **Audit trail**; open an asset's
  Transfers.
- **Expected:** Denied states ("not available"/forbidden) with **no member
  rows and no audit data** shown; transfer controls absent. Direct
  navigation by URL must not reveal data either.
- **If it fails:** Treat any displayed member/audit data as a defect:
  screenshot the page (without copying unrelated data into notes) and
  record the URL and account used.

## D. Viewer workflow

Sign out, then sign in as the viewer account (final section, H) — **Demo
Viewer**, role **Viewer** (read-only: `inventory.read` only).

### VIEW-01 — Read-only inventory

- **Steps:** Open **Inventory**; browse sites, assets, and the transfer
  history of the OWN-06 asset.
- **Expected:** All read data visible, identical to the owner's read view;
  **no** create/edit/archive controls and **no** transfer
  initiate/complete/cancel controls anywhere.
- **If it fails:** Record any write control offered and the page/route.

### VIEW-02 — Denied member management, transfers and audit

- **Steps:** Open **Members** and **Audit trail**; try an asset's
  **Transfers** action area.
- **Expected:** Denied states with **no protected data displayed** (no
  member list, no audit events, no export button), and no transfer action
  controls. This must hold on direct URL navigation, not just via menus.
- **If it fails:** Any protected data rendered for the viewer is a defect —
  screenshot, record URL/account, and stop there (do not attempt writes).

## E. Data integrity and audit checks

Run as owner after sections B–D.

### INT-01 — Transfer changed the correct assignment, history retained

- **Steps:** Open the OWN-06 asset: check current custodian/site against
  the completed transfer's to-snapshots, and confirm the transfer entry
  (initiator, completer, note, timestamps) is still listed in its history.
- **Expected:** Asset fields match the completed transfer; history is
  retained, not overwritten. A cancelled transfer (if you cancel one)
  leaves the asset unchanged.
- **If it fails:** Record asset fields vs transfer snapshots side by side.

### INT-02 — Audit events reflect the actions you performed

- **Steps:** In **Audit trail**, filter by action for the events generated
  above: `member.updated` (OWN-03), the invitation event (OWN-04),
  `asset.transfer.initiated` / `asset.transfer.completed` (OWN-05/06).
  As member (MEM-02) you may also have generated an asset event — check it
  appears now as owner.
- **Expected:** Each action has a matching event with actor, timestamp and
  request ID; summary counts move accordingly. Events are read-only — no
  edit/delete controls exist.
- **If it fails:** List which expected action has no event, with filters
  used and totals shown.

### INT-03 — CSV export matches the filtered view

- **Steps:** Apply a distinctive filter (e.g. action `member.updated`),
  note the on-screen count, export CSV, open the file, and compare header
  and row count/content.
- **Expected:** Same filtered records, header as in OWN-07, newest first.
- **If it fails:** Save the CSV (demo data only) as evidence and record
  counts from screen vs file.

### INT-04 — No other organisation's data exposed

- **Steps:** As owner, edit the organisation ID in the URL to a random
  UUID (or another organisation's ID if you ever create one) and reload.
  Also confirm **Your organizations** lists only memberships you hold.
- **Expected:** Denied/not-found response with **no data** from any other
  organisation; tenant context is derived server-side from your validated
  membership, never from the URL. (The demo seeds a single organisation,
  so cross-tenant leakage beyond this check cannot be exercised here.)
- **If it fails:** Record the URL used and exactly what data was rendered.

## F. Browser and usability checks

### USE-01 — Refresh, navigation and session lifetime

- **Steps:** Refresh each main page (Inventory, Members, Audit trail) as
  owner; use browser Back/Forward; leave the tab idle a few minutes and
  continue.
- **Expected:** Pages reload with the same data and your signed-in state;
  no stale or cross-account data after Back navigation.
- **If it fails:** Record page, action, and what stale/wrong content showed.

### USE-02 — Form validation and error feedback

- **Steps:** Submit the invite form empty and with an invalid email; start
  a transfer with no change (same custodian/site); try completing an
  already-completed transfer's action if offered.
- **Expected:** Clear validation/error messages attached to the form, no
  partial writes (no duplicate member, no duplicate transfer). Correct
  rejections (e.g. `NO_CHANGE`, already pending) are expected behaviour.
- **If it fails:** Record the exact message and whether any record was
  created despite the error (check the list/audit).

### USE-03 — Loading and empty states

- **Steps:** Apply audit filters that match nothing for this organisation;
  filter assets to a combination with no results.
- **Expected:** A readable empty state (no error, no crash), and clearing
  the filter restores results.
- **If it fails:** Record the filter and what was shown instead.

### USE-04 — Browser console errors

- **Steps:** Open developer tools (**Console**) before testing, then repeat
  the owner sign-in and one pass through Inventory → Members → Audit.
- **Expected:** No uncaught application errors. (Keycloak redirect/network
  noise, if any, note verbatim rather than assuming.)
- **If it fails:** Copy the exact console error text and the step that
  triggered it into your notes (no cookies/tokens — never paste request
  headers or session values).

### USE-05 — Desktop and narrow-screen usability

- **Steps:** Resize the window to a narrow width (~390px, a phone-sized
  viewport) and re-open Inventory, Members, and Audit trail; try completing
  one core action (e.g. open an asset's Transfers).
- **Expected:** Content remains readable and operable without horizontal
  breakage hiding primary actions; nothing requires desktop-only width.
- **If it fails:** Record viewport size, page, and the obscured/unusable
  control with a screenshot.

## G. Results recording

Complete one row per test **after** running it. Leave the result blank
until then — do not infer a pass from automated tests or from this guide.
Attach evidence screenshots (synthetic demo data only) as files or
references; never include passwords, cookies, tokens or request headers.

Environment: browser ____________________  date ____________  tester ____________

| Test ID | Test description | Pass / Fail / Not tested | Actual observation | Screenshot or evidence reference |
|---|---|---|---|---|
| ENV-01 | Stack healthy (`demo.sh health` all OK) before testing | | | |
| OWN-01 | Owner sign-in; open demo organisation | | | |
| OWN-02 | Inventory: 3 sites, 25 assets, filters/paging | | | |
| OWN-03 | Member role changed Member→Viewer→Member | | | |
| OWN-04 | Invitation created: `invited`, not linked | | | |
| OWN-05 | Asset transfer initiated (pending) | | | |
| OWN-06 | Transfer completed; custodian/site updated | | | |
| OWN-07 | Audit dashboard, filter, CSV export | | | |
| MEM-01 | Member reads inventory and transfer history | | | |
| MEM-02 | Member permitted asset write succeeds | | | |
| MEM-03 | Member denied Members/Audit; no data shown | | | |
| VIEW-01 | Viewer read-only inventory, no write controls | | | |
| VIEW-02 | Viewer denied Members/Audit/transfers; no data | | | |
| INT-01 | Transfer assignment correct; history retained | | | |
| INT-02 | Audit events match performed actions | | | |
| INT-03 | CSV rows match filtered on-screen records | | | |
| INT-04 | Foreign organisation ID in URL exposes nothing | | | |
| USE-01 | Refresh/back/session behaviour correct | | | |
| USE-02 | Form validation and error feedback correct | | | |
| USE-03 | Loading/empty states readable and recoverable | | | |
| USE-04 | No unexplained browser console errors | | | |
| USE-05 | Narrow-screen usability acceptable | | | |

Defects found (one line each: test ID, short title, severity you judge,
evidence reference): ______________________________________________________

## H. Demo credentials (synthetic demo accounts only)

> **Demo only.** These are the published synthetic accounts from the local
> Keycloak demo realm (`infra/keycloak/realm-opspilot-demo.json`). They
> exist solely for this disposable local stack. Never reuse them anywhere
> else, never use them with real data, and do not copy them into the
> README, commit messages, screenshots or defect reports. Sign in at
> <https://localhost:8443> → **Continue to sign in** (Keycloak form).

| Username | Password | Organisation role |
|---|---|---|
| `demo.admin` | `demo-admin-password` | Owner (Demo Admin) |
| `demo.user` | `demo-user-password` | Member (Demo User) |
| `demo.viewer` | `demo-viewer-password` | Viewer, read-only (Demo Viewer) |

Account-to-workflow map: owner → section B; member → section C; viewer →
section D. Sign out between workflows so each section tests its own
permission boundary.

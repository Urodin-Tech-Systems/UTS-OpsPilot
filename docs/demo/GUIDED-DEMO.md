# Guided OpsPilot demo walkthrough

> **Demo environment caveat (19 December 2026):** this walkthrough was written for the persistent local demo stack. A repeat smoke test authenticated but found a legacy inventory pagination issue, and that database predates the current email schema. Treat screenshots and exact screen behaviour as historical until the demo stack is safely refreshed and re-accepted. Do not reset or delete its volumes as part of this documentation update.

This walkthrough demonstrates the main OpsPilot workflows end-to-end. It follows one
connected story — sign in, look at the estate, manage who has access, move an
asset to a new custodian, then prove afterwards what happened — rather than
showing each screen in isolation. Everything below is the real application
running against the local demo stack with synthetic data; nothing is mocked.

Time needed: about 10–15 minutes. You will need the demo stack running (see
[Demo environment](DEMO-ENVIRONMENT.md)): from Git Bash on Windows, or any
POSIX shell,

```sh
bash scripts/demo/demo.sh up
bash scripts/demo/demo.sh health
```

Then open <https://localhost:8443> and accept the self-signed-certificate
warning — that is expected for a local demo and only affects your machine.
Do not run the destructive `reset` command for this walkthrough; `down`
and `up` preserve the demo data volumes.

The screenshots referenced here are genuine captures from the running demo
stack, kept under [`docs/quality/evidence/p0.6/`](../quality/evidence/p0.6/).
They use the same synthetic demo organisation, so hostnames end in
`.demo.invalid` and people are Demo Admin, Demo User, Demo Viewer and
Demo Invitee.

## 1. Sign in as the organisation owner

**What you do.** On the home page, choose **Continue to sign in**. The browser
redirects to the local Keycloak demo realm; sign in as:

| Username | Password | Role in this organisation |
|---|---|---|
| `demo.admin` | `demo-admin-password` | Owner |
| `demo.user` | `demo-user-password` | Member |
| `demo.viewer` | `demo-viewer-password` | Viewer (read-only) |

Use `demo.admin` for the main walkthrough. Afterwards you are returned to
**Your organizations** with *UTS Demo Organisation* listed; open it.

**Why it matters.** OpsPilot has no demo-login bypass and no tenant selector
you can type into. Authentication goes through real OIDC Authorization Code
with PKCE against the configured issuer, the API validates the token, and the
organisation context is derived server-side from your active membership.
That boundary is the product's core promise, so it is worth seeing it hold on
the very first screen.

**Expected result.** You land in the organisation workspace as Owner. Signing
in as `demo.viewer` later (step 6) shows the same data with the write controls
absent.

**Demo-only limitation.** Keycloak runs in `start-dev` mode with a file
database and a self-signed TLS certificate in front of the app. That is a
local demonstration IdP, not a production identity deployment.

## 2. Explore the inventory: sites and assets

**What you do.** Open **Inventory**. The **Sites** tab lists the seeded
locations (Demo HQ, Lilongwe Office, Primary Data Centre). Switch to the
**Assets** tab and page through the 25 seeded assets (20 on the first page,
5 on the second). Filter by status or site, open an asset's Edit form, and
note the archive/restore actions.

![Inventory sites](../quality/evidence/p0.6/inventory-sites.png)

![Inventory assets](../quality/evidence/p0.6/inventory-assets.png)

**Why it matters.** This is the operational record everything else hangs off:
which infrastructure exists, where it sits, and whether it is active,
in maintenance or archived. Assets can be implemented against a site only
within the same organisation, and archiving replaces deletion so history is
never silently destroyed.

**Expected result.** Sites and assets load for *this* organisation only.
Try changing the organisation ID in the URL to a random value: the server
rejects it, because the tenant comes from the validated membership, not
from the address bar.

**Demo-only limitation.** The seed inserts inventory rows directly, so a
completely fresh demo database has inventory but no audit events yet — those
appear once you act through the API in steps 3–4. That is deliberate: the
audit trail records real API mutations, not seed loading.

## 3. Manage members: roles and an invitation

**What you do.** Open **Members**. You will see the organisation details
(name is editable by an owner) and the member list with each person's role,
status and whether a sign-in account is linked. Change Demo User's role
from Member to Viewer using the **Role for Demo User** dropdown and
**Change role**, then change it back to Member. Then choose
**Invite member**, enter identity subject `demo-invitee`, email
`demo.invitee@demo.invalid`, display name `Demo Invitee`, role Viewer, and
confirm with **Send invitation**.

![Members workspace](../quality/evidence/p0.6/members-workspace.png)

**Why it matters.** Member administration is where tenant isolation becomes
day-to-day administration. Permissions are enforced on the server: an
organisation admin can manage only Member/Viewer accounts, nobody can modify
their own membership through this API, and the last active owner cannot be
demoted, suspended or removed. Every change is audited in the same
transaction as the update, so the record and the trail cannot drift apart.

**Expected result.** The role changes apply immediately and can be reverted.
The invitation creates a new membership row marked **INVITED** with
**Not linked yet** as its sign-in account, and the page counter updates.

**Demo-only limitation — read before presenting this.** No email is sent and
nothing has been "accepted". An invitation here records an `invited`,
unlinked membership only; linking a verified sign-in account remains an
operator provisioning action in the current identity architecture. Say
exactly that if asked — do not imply delivery or acceptance.

## 4. Transfer an asset: custody and site accountability

**What you do.** Back in **Inventory → Assets**, find an asset (for example
*Backup Storage 01*), note its current custodian, and choose **Transfers**.
Pick a **New custodian** (the other demo person) or **Unassign custodian**,
optionally change the **New site**, add a note such as `Walkthrough transfer`,
and choose **Initiate transfer**. The transfer appears as *pending*; then
choose **Complete transfer**.

![Asset transfers: initiate form and completed history](../quality/evidence/p0.6/asset-transfers.png)

**Why it matters.** "Who is responsible for this box, and where is it?" is
an accountability question, not just a stock record. The transfer lifecycle
freezes from/to custodian and site snapshots, who initiated and completed
it, and when. Completion re-validates the destination — the custodian must
still be an active member of this organisation and the site still active —
and applies the asset update, the transfer record and the audit event
atomically. Only one transfer per asset may be pending at a time.

**Expected result.** The asset's custodian label updates, the new entry
shows as *completed* with initiated-by/completed-by names, and the history
stays attached to the asset. Cancelling instead leaves the asset unchanged.
Left pending, it stays visible as pending rather than being lost.

**Demo-only limitation.** Custodians can only be members of the same demo
organisation (enforced by a composite database constraint), and the
transition is a human two-step — initiate, then complete or cancel. There
is deliberately no background approval workflow in the MVP.

## 5. Read the audit trail: dashboard, filters and CSV export

**What you do.** Open **Audit trail**. The summary at the top reports total
events, activity in the last 24 hours / 7 days / 30 days, distinct actions,
and the most common actions, resource types and actors — all computed from
this organisation's recorded events. In the **Action** filter type
`member.updated`, choose **Apply filters**, and confirm only matching events
are listed, newest first, each showing actor, resource, timestamp, request
ID and a short details summary (for example `role_to: viewer · role_from:
member`). Then choose **Export CSV** and open the downloaded
`opspilot-audit-export.csv`.

![Audit dashboard filtered to member.updated events](../quality/evidence/p0.6/audit-filtered.png)

**Why it matters.** This is the payoff of the previous steps: the role
changes, the invitation and the transfer you just performed are now a
tamper-evident, append-only record you can review or hand to someone else.
The export applies the same filters and tenant boundary as the screen, is
capped at 1,000 rows, and neutralises cells that begin with `=`, `+`, `-`
or `@` so an exported label cannot become a spreadsheet formula. Sensitive
detail keys are stripped before anything reaches the browser or the file.

**Expected result.** The filtered view shows the `member.updated` events
from step 3 (and `asset.transfer.initiated` / `asset.transfer.completed`
when the action filter is cleared), the summary counts move, and the CSV
opens with header
`occurred_at,action,actor_label,actor_member_id,entity_type,entity_id,request_id,details`.

**Demo-only limitation.** Counts reflect demo activity only — on a fresh
stack the trail starts empty and fills as you work, which is itself a good
thing to point out. Records cannot be edited or deleted from this view;
there is no such route in the API at all.

## 6. See the boundary from the other side (optional, two minutes)

**What you do.** Sign out and sign in as `demo.viewer`. Open **Members** and
**Audit trail**; then open an asset's transfers in **Inventory**.

**Why it matters.** Permissions are not just hidden buttons. The viewer
sees a denied state with no data — and no export button — on pages that
require `members.read` or `audit.read`, while in Inventory they can read the
transfer history but are offered no initiate/complete/cancel controls. The
server enforces the same checks on direct API calls; the UI merely reflects
them.

**Expected result.** "Members are not available" and "Audit trail is not
available" denied states, read-only inventory. This is the same behaviour
asserted by the automated tests listed in the
[evidence index](../quality/EVIDENCE-INDEX.md).

## Shutting down

```sh
bash scripts/demo/demo.sh down    # stops the stack, keeps demo volumes
bash scripts/demo/demo.sh up      # starts it again with the same demo data
```

`down` never deletes data. The destructive `reset` path requires an explicit
confirmation token and is not part of this walkthrough.

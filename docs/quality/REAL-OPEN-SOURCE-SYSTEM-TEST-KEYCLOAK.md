# Real Open-Source System Exercise — Keycloak through OpsPilot

> **Scope note:** this is a controlled integration exercise against a local Keycloak realm and an isolated synthetic OpsPilot test database. It is not a production identity deployment, a continuous monitoring collector test or an independent security review. The final MVP 3 report links the current acceptance result.

- **Execution date:** 17 December 2026
- **Result:** **PASS — controlled local end-to-end exercise**
- **Target:** Keycloak 26.3.2, the actual open-source identity server already running in the local OpsPilot demo environment.
- **OpsPilot environment:** current branch code, disposable E2E PostgreSQL/API and synthetic E2E identity. Persistent demo database was not used for OpsPilot test records.
- **Test implementation:** apps/web/e2e/real-keycloak-acceptance.spec.ts
- **Target endpoint:** http://localhost:8081/realms/opspilot-demo/.well-known/openid-configuration

## What was exercised

The test checked the live Keycloak OIDC discovery document, then used the current OpsPilot service registry and authenticated monitoring-ingestion contract to represent Keycloak as a managed service.

| Step | Actual result |
|---|---|
| Read Keycloak OIDC discovery document | HTTP 200; issuer and authorization/token/JWKS endpoints validated |
| Register Keycloak in OpsPilot | Created service keycloak-idp-20261217183144 |
| Create monitoring source | One active ingestion source created; one-time token used only in test memory |
| Send healthy heartbeat | HTTP 202; accepted as a new event |
| Send controlled critical alert | HTTP 202; accepted; monitoring-origin incident created |
| Replay same source event ID | HTTP 202 with duplicate: true; no duplicate event |
| Send invalid ingestion token | HTTP 401; rejected |
| Acknowledge incident | Passed |
| Start investigation | Passed |
| Add investigation note | Persisted and visible in activity history |
| Resolve incident | Passed; incident INC-001002 status is resolved |
| Send recovery heartbeat | HTTP 202; service returned to Healthy |
| Recheck Keycloak after exercise | HTTP 200; Keycloak remained available |
| Browser page errors | None |

## Persisted evidence

- Service ID: 591067ff-a183-4d5d-89ca-8bfe252fd46f
- Service identifier: keycloak-idp-20261217183144
- Service state: active
- Active monitoring sources: 1
- Stored monitoring events: 3 (healthy, critical test alert, recovery)
- Incident: INC-001002, critical, monitoring-origin, resolved
- Screenshot: apps/web/test-results/real-keycloak-opspilot-acceptance.png
- Playwright result: **1 passed**, 0 failed.

The service and incident remain in the disposable E2E database for inspection during the manual walkthrough.

## Important interpretation

This was a real target-system exercise: Keycloak was running as the actual quay.io/keycloak/keycloak:26.3.2 container, and the OIDC discovery endpoint was queried directly before and after the test.

The critical condition was a **controlled synthetic fault-injection event**. No Keycloak process, container or authentication endpoint was stopped. This kept the local environment safe while testing OpsPilot's event-to-incident workflow.

OpsPilot's current monitoring foundation is event-ingestion based. The test supplied events after checking Keycloak's real endpoint; it did **not** establish native scheduled HTTP polling, Prometheus scraping, Zabbix integration, or a production monitoring agent. Those require a collector or product-specific adapter that sends authenticated events to the documented ingestion endpoint.

## Environment issue found during preparation

The persistent demo application containers were built on 14 December and return 404 for the newer Services route. The persistent demo database is still at migration 0012_oidc_logout_hint; migration 0013 requires control-plane roles that are not provisioned in that older database. Role provisioning was attempted but stopped because the local demo control database password did not meet the current 16-character minimum. No migrations were applied, no demo data was reset, and no Docker volumes were deleted.

To avoid changing the persistent demo stack or weakening its local secrets, the real-system exercise ran against the disposable current-code E2E stack and the real Keycloak target. The persistent demo environment remains a separate upgrade task.

## Conclusion

The current OpsPilot implementation successfully handled a real open-source service record, authenticated event ingestion, duplicate delivery, invalid-token rejection, critical-event incident creation, operator acknowledgement/investigation/resolution and recovery health. This is a meaningful first real-system validation, but it does not prove automatic polling or a production monitoring integration.

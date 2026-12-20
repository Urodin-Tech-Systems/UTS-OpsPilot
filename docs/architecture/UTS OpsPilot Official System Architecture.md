# **UTS OpsPilot**

> **Long-range product and architecture concept (23 November 2026).** This is an aspirational specification. It includes capabilities, commercial models and AI functions that are not part of the current implementation. Do not use it to claim shipped features. The implementation baseline is described in [the root README](../../README.md), [current architecture](README.md) and [product scope](../product/MVP-SCOPE.md).

## **Official System Architecture, Commercial Product Specification & End-to-End Development Implementation Guide**


| **Document property** | **Details** |
| :---: | :---: |
| Document ID | UTS-OPS-SYS-001 |
| Version | 2.0 |
| Status | Development baseline – consolidated specification |
| Date | 23 November 2026 |
| Product owner | Urodin Tech Systems (UTS) |
| Product | UTS OpsPilot |
| Classification | Commercial AI-powered IT Operations and Infrastructure Management Platform |
| Architecture | Multi-tenant, API-first modular monolith |
| Initial development environment | Windows 11 Pro / Ubuntu WSL2 |
| Initial development commencement | 24 November 2026 |
| Primary languages | Python, TypeScript, SQL and Bash |
# **1. Executive Summary**
UTS OpsPilot is a commercial, AI-powered IT Operations and Infrastructure Management Platform developed and owned by Urodin Tech Systems.

The platform will provide organizations with a centralized environment to monitor, manage, investigate and improve their IT infrastructure and operational services.

OpsPilot will combine infrastructure inventory, service monitoring, event ingestion, incident management, technical documentation, AI-assisted diagnostics, controlled automation, operational reporting and managed-service capabilities.

It will be developed as a multi-tenant software-as-a-service (SaaS) platform, allowing multiple independent organizations to use one centrally managed deployment while maintaining strict data isolation.

The commercial model will combine:

- Monthly and annual software subscriptions.

- One-time implementation and onboarding services.

- Infrastructure monitoring and integration services.

- Managed IT operations and support contracts.

- Advanced AI and notification add-ons.

- Enterprise licensing.

- Managed Service Provider (MSP) and white-label licensing.

The platform must be designed for both commercial operation and professional engineering demonstration. Its development will demonstrate practical competence in software engineering, DevOps, cloud and Linux infrastructure, AI engineering, cybersecurity, automation, database administration and production operations.

**Product objective:** Build a deployable, maintainable and commercially viable IT operations platform that UTS can sell, operate, support and continuously improve.
# **2. Product Vision and Objectives**
## **2.1 Vision**
To provide organizations with intelligent, accessible and reliable IT operations management without requiring every organization to maintain a large internal infrastructure and DevOps team.
## **2.2 Objectives**
1. Centralize IT infrastructure and asset inventories.

2. Monitor infrastructure, applications and technical services.

3. Receive monitoring events from external systems.

4. Identify, correlate and manage operational incidents.

5. Assist technical teams through AI-powered diagnostics.

6. Maintain technical documentation and operational runbooks.

7. Manage maintenance, changes, backup records and recovery procedures.

8. Introduce controlled and auditable automation.

9. Support multiple organizations securely through one platform.

10. Generate subscription and service revenue for UTS.

11. Provide a foundation for future MSP, enterprise and white-label services.

12. Demonstrate professional software development and production DevOps capabilities.
## **2.3 Target customers**
- Small and medium-sized businesses.

- NGOs and development organizations.

- Healthcare organizations and private clinics.

- Financial institutions and other regulated businesses.

- Educational institutions.

- Internet service providers.

- IT consultancies.

- Managed Service Providers.

- Organizations with distributed infrastructure and limited internal IT capacity.
## **2.4 Target users**


| **User** | **Responsibilities** |
| :---: | :---: |
| Platform Administrator | Manages the overall OpsPilot platform |
| UTS Operations Administrator | Manages customer onboarding, platform operations and support |
| Organization Administrator | Manages one customer's users, integrations and settings |
| IT Manager | Oversees infrastructure and operational performance |
| Systems Administrator | Manages servers, services and incidents |
| DevOps Engineer | Manages deployments, pipelines and infrastructure |
| Network Engineer | Manages network assets and availability |
| IT Support Engineer | Investigates and resolves operational incidents |
| Security Administrator | Reviews security-related events and audit records |
| Management Viewer | Views reports and operational summaries |
| MSP Administrator | Manages delegated access to multiple customer organizations |
# **3. Product Scope**
## **3.1 Core capabilities**
OpsPilot will provide:

1. Identity and Access Management.

2. Organization and Tenant Management.

3. Subscription and Commercial Management.

4. Infrastructure and Asset Management.

5. IT Service Management.

6. Monitoring and Observability.

7. External Monitoring Integration and Event Ingestion.

8. Incident Management.

9. Problem Management.

10. Change Management.

11. Knowledge and Documentation Management.

12. Backup and Disaster Recovery Management.

13. AI Operations Assistant.

14. Reporting and Analytics.

15. Controlled Automation and Runbooks.

16. Notification and Escalation Management.

17. MSP and White-Label Management.

18. Platform Administration and Operations.
## **3.2 MVP operational workflow**
**Register infrastructure → Connect monitoring → Receive health events → Detect operational problems → Create or update incidents → Investigate → Obtain AI assistance → Resolve → Document → Report.**
## **3.3 Exclusions from the initial release**
The initial product will not:

- Provide unrestricted remote server administration.

- Execute arbitrary shell commands through an AI assistant.

- Replace established enterprise monitoring platforms.

- Automatically modify production firewalls or network configurations.

- Automatically restart production services without authorization.

- Collect patient-level clinical information.

- Connect to any employer, client or third-party production systems, or use confidential operational data.

- Attempt to become a full enterprise ERP or accounting platform.
# **4. Commercial Strategy and Monetization Architecture**
OpsPilot must be commercially ready by design, even though not all commercial features will be implemented in the first release.
## **4.1 Revenue streams**
### **A. SaaS subscriptions**
Customers pay monthly or annually for access to the platform.

Subscription pricing may depend on:

- Number of monitored assets.

- Number of users.

- Number of monitored services.

- Event ingestion volume.

- Data retention.

- AI usage allowance.

- Available integrations.

- Support level.
### **B. Implementation and onboarding**
UTS charges an implementation fee for:

- Infrastructure assessments.

- Monitoring configuration.

- Agent and collector installation.

- API and webhook integrations.

- Asset registration.

- Custom alert rules.

- Customer training.

- Documentation and handover.
### **C. Managed IT operations**
UTS offers ongoing operational support through service agreements.

Potential services:

- Infrastructure monitoring.

- Critical incident notification.

- Technical investigation.

- Remote support.

- Maintenance coordination.

- Backup monitoring.

- Operational reporting.

- Incident escalation.
### **D. Enterprise licensing**
Enterprise customers may receive:

- Custom subscription limits.

- Advanced integrations.

- Extended retention.

- Dedicated deployment options.

- Custom reporting.

- Enhanced support arrangements.

- Additional security and compliance controls.
### **E. MSP and white-label licensing**
Other IT providers can use OpsPilot to manage their own customer environments.

UTS charges a wholesale platform fee, per-customer fee or negotiated licensing fee.
### **F. Paid add-ons**
Potential add-ons include:

- Advanced AI incident analysis.

- AI-generated incident post-mortems.

- Extended event and log retention.

- SMS and WhatsApp escalation.

- Advanced reporting.

- Additional automation capacity.

- Priority support.
## **4.2 Initial commercial packages**
The platform must support configurable plans rather than hardcoded pricing.

| **Package** | **Intended customer** | **Capabilities** |
| :---: | :---: | :---: |
| Starter | Small businesses | Basic inventory, monitoring, incidents and standard notifications |
| Professional | Growing organizations | Advanced integrations, AI assistance, reporting and extended limits |
| Enterprise | Larger organizations | Custom limits, enhanced security, advanced support and enterprise integrations |
| MSP | IT service providers | Multiple customer organizations, delegated administration and optional white-labeling |
Prices, currencies, billing intervals, quotas and feature entitlements must be configurable by authorized platform administrators.

Pricing should be researched and validated against operating costs, payment fees, support requirements and customer demand before publication.
## **4.3 Commercial architecture requirements**
The backend must include:

- Product and subscription plans.

- Plan features and entitlements.

- Customer subscriptions.

- Subscription lifecycle management.

- Billing periods.

- Invoices.

- Payment transactions.

- Payment attempts.

- Refund and reversal records.

- Usage metering.

- Quota enforcement.

- Subscription renewal processing.

- Grace periods.

- Suspension and reactivation.

- Customer billing history.

- Commercial audit logs.

Subscription management must be independent of any single payment provider.
# **5. Payment Gateway and Billing Integration**
## **5.1 Payment architecture**
OpsPilot will provide a dedicated payment abstraction layer.

The platform's billing module communicates with a common payment interface. Provider-specific implementations communicate with external gateways.

Initial payment providers to evaluate:

- PayChangu.

- OneKhusa.

- Other suitable Malawi payment aggregators and banking gateways.

- International gateways where customer geography and merchant eligibility permit.

Provider selection must consider merchant onboarding, regulatory status, supported countries, currencies, collection methods, settlement arrangements, API documentation, fees, refunds, webhooks and subscription-renewal capabilities.
## **5.2 Payment methods**
The architecture should accommodate:

- Airtel Money.

- TNM Mpamba.

- Bank transfers.

- Visa and Mastercard.

- Other supported mobile-money and bank payment methods.

- Manual payment confirmation where required.

The availability of each method depends on the selected payment provider and merchant agreement.
## **5.3 Payment processing workflow**
1. Customer selects a subscription plan.

2. Backend calculates the amount, currency, billing period and applicable taxes or fees.

3. Billing module creates an invoice and pending payment record.

4. Payment adapter initiates a transaction with the selected provider.

5. Customer completes payment using the provider's hosted checkout or supported payment flow.

6. Provider sends a webhook or transaction notification.

7. Backend validates the notification and verifies the transaction with the provider where appropriate.

8. Payment transaction is updated.

9. Billing module marks the invoice as paid.

10. Subscription is activated or renewed.

11. Customer receives a receipt and subscription confirmation.

**The platform must never activate a paid subscription based only on a browser redirect or a customer-supplied success message.**

Payment confirmation must be server-side and verifiable.
## **5.4 Subscription renewal**
OpsPilot will own subscription lifecycle management.

Recurring billing must support:

- Monthly and annual billing.

- Renewal dates.

- Payment reminders.

- Payment attempts.

- Failed payment states.

- Retry schedules.

- Grace periods.

- Suspension.

- Reactivation.

- Cancellation.

- Renewal receipts.

A gateway may support recurring payments directly, or it may require a fresh customer-authorized payment for each renewal. This must be handled through provider capabilities rather than assumed.

No automatic debit or stored payment authorization should be used unless the payment provider explicitly supports it and the customer has given the required authorization.
## **5.5 Payment security**
- Never store raw card numbers or CVV values.

- Prefer provider-hosted checkout.

- Keep provider secret keys server-side.

- Encrypt sensitive provider configuration.

- Validate webhook signatures.

- Verify payment status independently.

- Use idempotency keys.

- Prevent duplicate payment processing.

- Maintain immutable transaction references.

- Record refunds and reversals.

- Restrict access to financial records.

- Maintain a complete audit trail.

The platform must not store payment credentials unnecessarily or assume responsibility for card-data processing when a hosted gateway can handle it.
## **5.6 Payment abstraction interface**
The backend should expose a provider-neutral interface with operations such as:

- Create payment.

- Verify payment.

- Retrieve transaction status.

- Handle provider webhook.

- Initiate refund where supported.

- Retrieve supported payment methods.

- Check provider availability.

The initial implementation should integrate one suitable provider end-to-end, then add additional providers through independent adapters.
## **5.7 Manual payment support**
Some customers may initially pay through bank transfer or mobile-money arrangements outside the integrated checkout.

The billing module must therefore support:

- Manual payment submission.

- Proof-of-payment attachment.

- Authorized finance review.

- Payment approval or rejection.

- Transaction reference capture.

- Audit records.

- Invoice reconciliation.

Manual confirmation must be restricted to authorized staff.
# **6. Multi-Tenant SaaS Architecture**
## **6.1 Tenant model**
OpsPilot will use a shared application deployment with logically isolated customer organizations.

Each organization will have its own:

- Users.

- Roles and permissions.

- Assets.

- Services.

- Monitoring integrations.

- API credentials.

- Events.

- Incidents.

- Knowledge documents.

- Reports.

- Subscription.

- Usage records.

- Audit history.

The organization is the primary tenant boundary.
## **6.2 Tenant isolation requirements**
- Every tenant-owned record must be associated with an organization.

- Tenant context must be derived from authenticated identity or integration credentials.

- Backend authorization must enforce tenant boundaries.

- Client-supplied organization identifiers must never override authenticated tenant context.

- Database queries must be tenant-scoped.

- Background workers must preserve tenant context.

- AI retrieval must enforce tenant permissions.

- File and document access must be tenant-scoped.

- Cross-tenant access must be tested explicitly.

- Administrative cross-tenant access must require privileged platform permissions and generate audit events.

PostgreSQL Row-Level Security may be introduced as an additional protection layer after the initial application-level tenant model is established and tested.
## **6.3 MSP hierarchy**
The commercial architecture should support:

**UTS Platform → MSP Partner → Customer Organizations → Departments / Teams → Infrastructure and Services.**

An MSP must only access organizations explicitly assigned to it.

White-label branding, partner billing and delegated administration will be introduced in an advanced commercial release.
# **7. Technical Architecture**
## **7.1 Architectural approach**
Start with a **modular monolith**.

A modular monolith provides one deployable backend while maintaining clear separation between business domains.

This reduces deployment and operational complexity during initial development.

Redis, dedicated workers and separate services will be introduced when justified by workload, reliability or scaling requirements.
## **7.2 High-level architecture**
Customer systems and integrations communicate with OpsPilot through authenticated APIs and connectors.

The application processes incoming information and exposes the resulting operational state through the frontend.

Main components:

1. Customer and MSP interfaces.

2. Web frontend.

3. API backend.

4. Identity and tenant management.

5. Commercial and billing modules.

6. Monitoring integrations.

7. Event processing.

8. Incident and problem management.

9. AI services.

10. Background workers.

11. Database and document storage.

12. Notifications.

13. Platform administration.

14. Observability and audit infrastructure.
## **7.3 Official technology stack**


| **Layer** | **Technology** |
| :---: | :---: |
| Frontend | Next.js |
| UI framework | React |
| Frontend language | TypeScript |
| Styling | Tailwind CSS |
| Backend | Python / FastAPI |
| ORM | SQLAlchemy 2.x |
| Validation | Pydantic |
| Database | PostgreSQL |
| Database migrations | Alembic |
| GIS | PostGIS, later |
| Vector search | pgvector, AI phase |
| Cache and queues | Redis, later |
| Background processing | Dedicated Python workers, later |
| Containers | Docker |
| Local orchestration | Docker Compose |
| Web server / reverse proxy | Nginx |
| Version control | Git / GitHub |
| CI/CD | GitHub Actions |
| Backend testing | Pytest |
| Frontend testing | Vitest / React Testing Library |
| E2E testing | Playwright |
| API documentation | OpenAPI |
| Metrics | Prometheus |
| Dashboards | Grafana |
| Logs | Structured JSON |
| Telemetry | OpenTelemetry, later |
| Infrastructure as Code | Terraform |
| Configuration management | Ansible |
| Container scanning | Trivy |
| Advanced orchestration | Kubernetes / Helm |
| Scripting | Bash / PowerShell |
Python and TypeScript are the primary implementation languages. PHP and Java remain secondary skills for future integration requirements.
## **7.4 Development and deployment environments**
Development environment:

- Dell XPS 15 9500.

- Windows 11 Pro.

- Ubuntu through WSL2.

- VS Code.

- Git and GitHub.

- Python.

- Node.js and npm.

- Docker.

- AI-assisted engineering tools.

Production environment:

- Ubuntu Linux server infrastructure.

- Docker-based application deployment.

- Nginx reverse proxy.

- PostgreSQL.

- Redis when required.

- Secure secrets management.

- TLS certificates.

- Monitoring and backups.

Vercel may be used for suitable frontend previews or deployments. It does not replace the Linux infrastructure lab, container deployment, server administration and production DevOps work required by this project.
# **8. Functional Module Specifications**
## **8.1 Identity and Access Management**
Responsibilities:

- User registration and invitation.

- Login and logout.

- Password reset.

- Password hashing using Argon2id.

- Session and token management.

- Refresh token rotation.

- Role management.

- Permission management.

- Account activation and suspension.

- Activity auditing.

Roles must be configurable and permissions enforced by the backend.
## **8.2 Organization Management**
Responsibilities:

- Create and manage organizations.

- Manage departments and teams.

- Assign organization administrators.

- Configure organization details.

- Configure time zones and preferences.

- Manage integration ownership.

- Assign support arrangements.

- Associate subscriptions and invoices.
## **8.3 Subscription and Commercial Management**
Responsibilities:

- Define plans.

- Configure features and quotas.

- Create customer subscriptions.

- Manage billing cycles.

- Create invoices.

- Process payments.

- Verify payment notifications.

- Track payment failures.

- Manage subscription renewal and cancellation.

- Record usage.

- Enforce entitlements.

- Manage refunds and manual payments.

- Generate billing reports.
## **8.4 Infrastructure and Asset Management**
Supported assets:

- Physical servers.

- Virtual machines.

- Workstations.

- Network switches.

- Routers.

- Firewalls.

- Storage systems.

- Cloud resources.

- Databases.

- Applications.

- Containers.

- Other infrastructure components.

Asset information:

- Asset identifier.

- Hostname.

- IP address.

- Operating system.

- Environment.

- Location.

- Asset type.

- Owner.

- Organization.

- Service association.

- Monitoring status.

- Lifecycle status.

- Technical metadata.
## **8.5 Service Management**
Manage technical and business services.

Capabilities:

- Service registration.

- Service ownership.

- Service criticality.

- Dependencies.

- Availability.

- Associated assets.

- Monitoring configuration.

- Service health overview.
## **8.6 Monitoring and Observability**
OpsPilot will consume monitoring information from established monitoring tools rather than attempt to replace them.

Initial monitoring integrations:

- Prometheus.

- Node Exporter.

- HTTP health checks.

- Application health endpoints.

- Docker-related monitoring.

- Authenticated external APIs.

Metrics may include:

- CPU usage.

- Memory utilization.

- Disk usage.

- Network traffic.

- Service availability.

- HTTP response status.

- Application health.

- Database health where supported.
## **8.7 External Monitoring Integration and Event Ingestion**
This is a core architectural capability.

OpsPilot must support both push and pull integration.
### **Push ingestion**
External agents, applications, webhooks and monitoring systems send health observations, alerts and events to OpsPilot.

Initial endpoint:

`POST /api/v1/ingestion/events`

The endpoint must support:

- Integration authentication.

- Tenant resolution.

- Payload validation.

- Schema versioning.

- Event identification.

- Duplicate prevention.

- Rate limiting.

- Payload size limits.

- Durable acceptance.

- Asynchronous processing.

- Error tracking.

- Audit logging.

A successful ingestion request should return HTTP `202 Accepted` after the event has been durably accepted for processing.
### **Example event payload**
`{` `   "schema_version": "1.0", ` `   "event_id": "evt-20261124-0001", ` `   "source": { ` `     "name": "client-monitoring-agent", ` `     "type": "application" ` `   }, ` `   "asset_id": "srv-001", ` `   "service_id": "svc-001", ` `   "event_type": "health_check", ` `   "severity": "critical", ` `   "status": "down", ` `   "message": "Database service is unavailable", ` `   "observed_at": "2026-11-24T08:30:00Z", ` `   "metadata": { ` `     "environment": "production", ` `     "hostname": "db-server-01" ` `   } ` `}`

The organization identity must be derived from the authenticated integration credential, not trusted from the request body.
### **Example response**
`{` `   "success": true, ` `   "event_id": "evt-20261124-0001", ` `   "ingestion_id": "ing-000001", ` `   "status": "accepted" ` `}`
### **Pull integration**
OpsPilot will retrieve monitoring data from external systems through authorized connectors.

Initial connector:

- Prometheus API.

Future connectors:

- Zabbix.

- Grafana Alerting.

- Nagios.

- Other monitoring APIs.

Connectors must support:

- Credential management.

- Polling configuration.

- Connection status.

- Last successful synchronization.

- Retry handling.

- Error reporting.

- Rate limits.

- Least-privilege access.
### **Metrics versus events**
High-frequency time-series metrics must not be treated as ordinary individual alert events.

Prometheus and appropriate metrics integrations will handle time-series collection. The event ingestion API will primarily receive discrete events, alerts and health observations.
### **Event processing pipeline**
1. Authenticate the integration.

2. Resolve the organization.

3. Validate the payload.

4. Check event identity and idempotency.

5. Persist the raw event.

6. Normalize the event.

7. Map assets and services.

8. Classify severity.

9. Correlate related events.

10. Apply incident creation or update rules.

11. Notify authorized users where necessary.

12. Record processing outcome.

Raw events, normalized operational events and incidents must be separate records.
### **Client integration experience**
The product should progressively provide:

- Integration setup wizard.

- API key creation.

- Key rotation and revocation.

- Integration templates.

- Webhook examples.

- Agent registration.

- Health-check examples.

- Connection testing.

- Last-seen status.

- Integration error reporting.

A lightweight UTS agent may be developed when established collectors are insufficient.

Do not initially build a replacement for established monitoring collectors.
## **8.8 Incident Management**
Incident workflow:

`NEW → ACKNOWLEDGED → INVESTIGATING → RESOLVED → CLOSED`

Additional state:

`ON_HOLD`

Priority levels:

- P1 – Critical.

- P2 – High.

- P3 – Medium.

- P4 – Low.

Capabilities:

- Incident creation.

- Assignment.

- Prioritization.

- Event history.

- Investigation notes.

- Resolution details.

- Related assets and services.

- Related incidents.

- AI assistance.

- Escalation.

- Closure review.
## **8.9 Alert Correlation and Noise Reduction**
The system must reduce unnecessary incident creation.

Capabilities:

- Duplicate detection.

- Alert grouping.

- Time-window correlation.

- Service dependency awareness.

- Suppression rules.

- Maintenance-window suppression.

- Root-cause candidate identification.

- Configurable incident creation thresholds.

For example, a database outage may generate several downstream application failures. OpsPilot should attempt to group these into one operational incident while preserving the individual event history.

AI-generated root-cause suggestions must be distinguishable from verified findings.
## **8.10 Problem Management**
Manage recurring incidents and underlying causes.

Capabilities:

- Problem records.

- Related incidents.

- Root-cause analysis.

- Workarounds.

- Corrective actions.

- Known errors.

- Review and closure.
## **8.11 Change Management**
Capabilities:

- Change requests.

- Change category.

- Business justification.

- Risk assessment.

- Impact assessment.

- Approval workflow.

- Implementation plan.

- Rollback plan.

- Implementation records.

- Post-implementation review.
## **8.12 Knowledge Management**
Store:

- SOPs.

- Runbooks.

- Deployment guides.

- Troubleshooting procedures.

- Network diagrams.

- Backup and recovery procedures.

- Frequently asked questions.

- Technical documentation.

Requirements:

- Searchable documents.

- Versioning.

- Access restrictions.

- Tenant isolation.

- Document ownership.

- Revision history.
## **8.13 Backup and Disaster Recovery Management**
Capabilities:

- Backup schedules.

- Backup execution records.

- Backup verification.

- Retention policies.

- Recovery objectives.

- Restoration tests.

- Recovery documentation.

A successful backup job must not automatically be treated as proof that restoration works.

RPO and RTO must be defined for each relevant deployment and service.
## **8.14 AI Operations Assistant**
The AI assistant will support:

- Incident investigation.

- Log interpretation.

- Monitoring interpretation.

- Similar incident retrieval.

- Root-cause assistance.

- Runbook retrieval.

- Technical troubleshooting.

- Operational report drafting.

- Change and maintenance summaries.

AI architecture:

1. Provider adapter.

2. Model configuration.

3. Prompt templates.

4. Context builder.

5. Retrieval system.

6. Tool registry.

7. Permission checks.

8. Response validation.

9. Usage and cost tracking.

10. AI audit records.
### **Retrieval-augmented generation**
Knowledge pipeline:

`Upload → Extract → Clean → Chunk → Generate Embeddings → Store in pgvector → Retrieve Relevant Context → Generate Grounded Response`

Access permissions must be applied before documents or operational records enter AI context.
### **AI safety**
AI must distinguish:

- Verified observations.

- Historical records.

- Retrieved documentation.

- Hypotheses.

- Recommendations.

Initial AI tools should be read-only.

Sensitive actions require explicit authorization, defined tools, risk classification, human approval and audit records.

No unrestricted shell execution or database access.
## **8.15 Reporting and Analytics**
Reports:

- Infrastructure inventory.

- Service availability.

- Incident volume.

- Incident severity.

- Resolution time.

- Recurring incidents.

- Change activity.

- Backup performance.

- Monitoring coverage.

- Subscription usage.

- Customer usage.

- Platform operating costs.
## **8.16 Controlled Automation and Runbooks**
Automation must use registered and approved actions.

Examples:

- Restarting an approved non-critical service.

- Checking service status.

- Collecting diagnostic information.

- Running approved cleanup procedures.

- Executing approved backup verification.

- Generating operational reports.

Every automation action must include:

- Registered action identifier.

- Required permissions.

- Risk classification.

- Approval requirements.

- Execution parameters.

- Timeout.

- Retry policy.

- Execution result.

- Audit record.

- Rollback procedure where applicable.

High-risk actions require human approval.
## **8.17 Notification and Escalation Management**
Notification channels:

- Email.

- In-platform notifications.

- SMS through supported providers.

- WhatsApp through approved business messaging providers.

- Future integrations such as collaboration platforms.

Capabilities:

- Notification preferences.

- Severity-based routing.

- Escalation policies.

- Delivery tracking.

- Retry handling.

- Quiet hours.

- Maintenance windows.

- Notification history.

Notification providers must use adapters to avoid vendor lock-in.
## **8.18 MSP and White-Label Management**
Advanced commercial capabilities:

- Partner registration.

- MSP administrator roles.

- Delegated customer administration.

- Customer organization management.

- Partner-level reporting.

- Wholesale licensing.

- Branding configuration.

- Custom domains where supported.

- Partner usage limits.

- Partner billing.

MSPs must not gain unrestricted access to customers outside their assigned scope.
## **8.19 Platform Administration and UTS Operations**
UTS must have a dedicated administrative interface.

Capabilities:

- Customer onboarding.

- Organization management.

- Subscription oversight.

- Payment and invoice review.

- Usage monitoring.

- Platform health.

- Integration status.

- Support requests.

- SLA monitoring.

- Security events.

- Background worker health.

- Database health.

- Backup status.

- Deployment information.

- Operational audit logs.

Platform administrators must be able to manage the SaaS without bypassing application security controls.
# **9. Database Architecture**
## **9.1 Database principles**
- PostgreSQL as the primary database.

- UUID primary identifiers.

- UTC timestamps.

- Foreign-key relationships.

- Appropriate indexes.

- Tenant ownership on organization-scoped entities.

- Alembic database migrations.

- SQLAlchemy 2.x models.

- Transactional consistency.

- Documented database changes.
## **9.2 Core entities**
### **Identity and organization**
- organizations

- departments

- teams

- users

- roles

- permissions

- user_roles

- sessions

- invitations

- audit_logs
### **Commercial and billing**
- plans

- plan_features

- plan_entitlements

- subscriptions

- subscription_items

- invoices

- invoice_items

- payment_providers

- payment_transactions

- payment_attempts

- payment_webhook_events

- refunds

- usage_records

- billing_periods
### **Infrastructure and operations**
- assets

- asset_types

- locations

- services

- service_dependencies

- monitoring_sources

- monitoring_integrations

- ingestion_credentials

- operational_events

- raw_ingestion_events

- event_processing_records

- incidents

- incident_events

- problems

- changes

- change_approvals
### **Knowledge and AI**
- knowledge_documents

- document_chunks

- ai_sessions

- ai_messages

- ai_usage_records

- ai_tool_executions
### **Automation and recovery**
- automation_jobs

- automation_executions

- automation_approvals

- backups

- backup_jobs

- restoration_tests
### **Notifications and platform operations**
- notification_channels

- notification_rules

- notification_deliveries

- escalation_policies

- support_requests

- platform_health_records
## **9.3 Credential handling**
Integration API keys must be stored as secure hashes where possible, not plaintext.

Payment provider secrets must be encrypted using an appropriate secrets-management approach.

Secrets must never appear in logs, API responses, Git repositories or ordinary audit records.
## **9.4 Data retention**
Retention must be configurable by data category and subscription entitlement.

Examples:

- Raw ingestion events.

- Normalized events.

- Incident history.

- Audit records.

- Metrics.

- AI interaction records.

- Billing records.

Legal and contractual retention requirements must override ordinary commercial retention settings.
# **10. API Architecture**
## **10.1 API standards**
- REST and JSON.

- Versioned endpoints.

- Base path `/api/v1`.

- OpenAPI documentation.

- Authentication and authorization.

- Pagination.

- Filtering and sorting.

- Structured errors.

- Request validation.

- Rate limiting.

- Idempotency where appropriate.
## **10.2 Initial API catalogue**
### **Identity**
- `POST /api/v1/auth/login`

- `POST /api/v1/auth/refresh`

- `POST /api/v1/auth/logout`

- `POST /api/v1/auth/password-reset`
### **Organizations**
- `GET /api/v1/organizations`

- `POST /api/v1/organizations`

- `GET /api/v1/organizations/{id}`
### **Infrastructure**
- `GET /api/v1/assets`

- `POST /api/v1/assets`

- `GET /api/v1/assets/{id}`

- `PATCH /api/v1/assets/{id}`
### **Services**
- `GET /api/v1/services`

- `POST /api/v1/services`

- `GET /api/v1/services/{id}`
### **Incidents**
- `GET /api/v1/incidents`

- `POST /api/v1/incidents`

- `GET /api/v1/incidents/{id}`

- `PATCH /api/v1/incidents/{id}`
### **Monitoring and ingestion**
- `GET /api/v1/monitoring/overview`

- `POST /api/v1/ingestion/events`

- `GET /api/v1/integrations`

- `POST /api/v1/integrations`

- `GET /api/v1/integrations/{id}`
### **Knowledge and AI**
- `GET /api/v1/knowledge`

- `POST /api/v1/knowledge`

- `POST /api/v1/ai/assist`
### **Billing**
- `GET /api/v1/billing/plans`

- `GET /api/v1/billing/subscription`

- `POST /api/v1/billing/checkout`

- `GET /api/v1/billing/invoices`

- `GET /api/v1/billing/payments`

- `POST /api/v1/billing/cancel`
### **Payment webhooks**
- `POST /api/v1/webhooks/payments/{provider}`

Payment webhook endpoints must validate the provider's authentication or signature requirements and safely process retries.
### **Reporting**
- `GET /api/v1/reports/overview`

- `GET /api/v1/reports/incidents`

- `GET /api/v1/reports/usage`

The exact endpoint contracts will be finalized during API design and documented in OpenAPI.
# **11. Repository and Project Structure**
Official repository:

`uts-opspilot`

Recommended monorepo:

`uts-opspilot/` `│` `├── frontend/` `│   ├── app/` `│   ├── components/` `│   ├── features/` `│   ├── hooks/` `│   ├── lib/` `│   ├── services/` `│   ├── types/` `│   ├── tests/` `│   └── package.json` `│` `├── backend/` `│   ├── app/` `│   │   ├── api/` `│   │   ├── core/` `│   │   ├── models/` `│   │   ├── schemas/` `│   │   ├── repositories/` `│   │   ├── services/` `│   │   ├── modules/` `│   │   │   ├── auth/` `│   │   │   ├── organizations/` `│   │   │   ├── commercial/` `│   │   │   ├── billing/` `│   │   │   ├── payments/` `│   │   │   ├── assets/` `│   │   │   ├── services/` `│   │   │   ├── monitoring/` `│   │   │   ├── ingestion/` `│   │   │   ├── incidents/` `│   │   │   ├── problems/` `│   │   │   ├── changes/` `│   │   │   ├── knowledge/` `│   │   │   ├── backups/` `│   │   │   ├── ai/` `│   │   │   ├── automation/` `│   │   │   ├── notifications/` `│   │   │   ├── reporting/` `│   │   │   └── msp/` `│   │   └── main.py` `│   │` `│   ├── migrations/` `│   ├── tests/` `│   └── pyproject.toml` `│` `├── infrastructure/` `│   ├── docker/` `│   ├── nginx/` `│   ├── prometheus/` `│   ├── grafana/` `│   ├── terraform/` `│   ├── ansible/` `│   └── monitoring/` `│` `├── agents/` `│   └── client-agent/` `│` `├── scripts/` `│` `├── docs/` `│   ├── architecture/` `│   ├── database/` `│   ├── api/` `│   ├── security/` `│   ├── commercial/` `│   ├── deployment/` `│   ├── operations/` `│   ├── decisions/` `│   └── user-guides/` `│` `├── .github/` `│   └── workflows/` `│` `├── docker-compose.yml` `├── .env.example` `├── .gitignore` `├── README.md` `└── LICENSE`

Directories will be created progressively as modules are implemented. Do not create empty structures merely to make the repository look complete.
# **12. Security Architecture**
Security must be implemented throughout development, not postponed until deployment.
## **12.1 Application security**
- Argon2id password hashing.

- Secure token handling.

- Refresh token rotation.

- Session revocation.

- Login rate limiting.

- Input validation.

- SQL injection prevention.

- XSS protection.

- CSRF protection where applicable.

- Secure HTTP headers.

- CORS restrictions.

- Permission-level authorization.

- Tenant isolation.

- Audit logging.
## **12.2 Infrastructure security**
- TLS for public traffic.

- SSH key authentication.

- Firewall restrictions.

- Least-privilege service accounts.

- Restricted container privileges.

- Private database networking.

- Secure backup storage.

- Secrets management.

- Container vulnerability scanning.

- Controlled administrative access.
## **12.3 Integration security**
- Scoped integration credentials.

- API key rotation.

- Credential revocation.

- Webhook signature validation.

- Request size limits.

- Replay protection.

- Rate limits.

- Event source identification.

- Secure connector credentials.
## **12.4 AI security**
- Permission checks before retrieval.

- Tenant-scoped AI context.

- Restricted tool registry.

- Read-only default access.

- Human approval for sensitive actions.

- AI usage auditing.

- Protection against prompt injection in retrieved documents.

- No unauthorized confidential information sent to external models.
## **12.5 Data protection**
Development and demonstrations must use synthetic data.

Never use:

- Real patient information.

- Confidential employer records.

- Production credentials.

- Private organizational network configurations.

- Proprietary scripts or documents without authorization.

- Unauthorized infrastructure scans.

UTS OpsPilot must be developed independently of employer or client production systems.
# **13. Testing and Quality Assurance**
## **13.1 Testing levels**


| **Testing level** | **Purpose** |
| :---: | :---: |
| Unit | Validate individual functions and components |
| Integration | Validate module interactions |
| API | Validate request and response contracts |
| Database | Validate data integrity and migrations |
| Frontend | Validate interface behaviour |
| End-to-end | Validate complete workflows |
| Security | Identify vulnerabilities and access-control failures |
| Performance | Validate workload handling |
| Recovery | Validate backups and restoration |
## **13.2 Tools**
- Pytest.

- HTTPX.

- Vitest.

- React Testing Library.

- Playwright.

- Ruff.

- Type checking.

- Trivy.

- GitHub Actions.
## **13.3 Mandatory multi-tenant tests**
The test suite must verify:

- Customer A cannot retrieve Customer B's assets.

- Customer A cannot view Customer B's incidents.

- Integration credentials cannot write to another tenant.

- Background jobs preserve tenant ownership.

- AI retrieval does not cross tenant boundaries.

- MSP users can only access assigned customers.

- Subscription entitlements are enforced server-side.
## **13.4 Definition of Done**
A feature is complete only when:

1. Requirements are documented.

2. Implementation is committed to Git.

3. Input validation is present.

4. Authentication and authorization are implemented.

5. Tenant boundaries are tested where applicable.

6. Automated tests pass.

7. Error handling is implemented.

8. Documentation is updated.

9. No known critical security defect remains.

10. Acceptance criteria are satisfied.
# **14. DevOps, CI/CD and Infrastructure**
## **14.1 Development lifecycle**
`Requirement → Architecture → Task Breakdown → Implementation → Tests → Review → Fixes → Git Commit → Documentation → Release`

AI coding agents may assist with implementation, but generated code must be inspected, understood, tested and reviewed before acceptance.
## **14.2 Git workflow**
- Main branch for stable releases.

- Feature branches for development.

- Pull requests for changes.

- Meaningful commits.

- Automated tests.

- Code review.

- Protected main branch where available.

- Release tags.
## **14.3 CI/CD pipeline**
GitHub Actions should progressively implement:

1. Code checkout.

2. Dependency installation.

3. Linting.

4. Type checking.

5. Unit testing.

6. Integration testing.

7. Security scanning.

8. Container image build.

9. Image publishing.

10. Staging deployment.

11. Deployment validation.

12. Approved production deployment.

Production deployment must include rollback procedures.
## **14.4 Infrastructure as Code**
Terraform will manage supported infrastructure provisioning.

Ansible will manage server configuration and application setup.

Docker Compose will provide the initial application deployment model.

Kubernetes and Helm are advanced-stage technologies, not MVP prerequisites.
## **14.5 Production topology**
`                    INTERNET ` `                        | ` `                     DNS / TLS ` `                        | ` `                  Firewall / WAF ` `                        | ` `                   NGINX Proxy ` `                        | ` `               ------------------- ` `               |                 | ` `           Next.js UI         FastAPI ` `                                 | ` `                      --------------------- ` `                      |         |         | ` `                  PostgreSQL  Redis    Workers ` `                      |         |         | ` `                      --------------------- ` `                                 | ` `                       External Integrations ` `                      /       |        \ ` `                 Monitoring  Payments  Notifications `

PostgreSQL and Redis must not be publicly exposed.

The actual deployment topology may use separate servers or managed services as operational requirements grow.
# **15. Production Deployment Strategy**
## **15.1 Deployment environments**
Maintain separate environments:

- Development.

- Testing.

- Staging.

- Production.

Production secrets, databases and customer data must never be copied into ordinary development environments.
## **15.2 Deployment requirements**
- Domain and DNS configuration.

- TLS certificates.

- Firewall configuration.

- Nginx reverse proxy.

- Application containers.

- Database provisioning.

- Secrets management.

- Environment configuration.

- Database migrations.

- Initial administrator provisioning.

- Backup configuration.

- Monitoring.

- Logging.

- Deployment validation.

- Rollback procedures.
## **15.3 Initial hosting strategy**
Start with a cost-conscious Linux VPS or suitable cloud infrastructure.

The initial deployment should be sized according to actual application workload, database requirements, expected customer count and storage needs.

Avoid premature high-cost infrastructure.

Vercel may host suitable frontend components or previews, while the backend and infrastructure lab remain independently deployable.
## **15.4 Production acceptance**
A release cannot be considered production-ready merely because the homepage loads.

Acceptance requires:

- Successful login.

- Tenant isolation.

- Working core workflows.

- Database persistence.

- API health.

- Monitoring.

- Error logging.

- Backup verification.

- Restore testing.

- Secure secrets.

- TLS.

- Deployment rollback.

- Operational documentation.
# **16. Post-Deployment Operations and Service Management**
OpsPilot must be operated as a real commercial service after release.
## **16.1 UTS internal operational responsibilities**
UTS must monitor:

- Platform availability.

- API response times.

- Application errors.

- Database health.

- Background worker health.

- Queue backlog.

- Event ingestion failures.

- Payment processing failures.

- Notification delivery.

- Storage capacity.

- Resource consumption.

- Security events.

- Backup success.

- Restore readiness.

- Subscription and usage processing.
## **16.2 Customer support operations**
The platform should support:

- Customer support requests.

- Incident escalation.

- Support ownership.

- Priority classification.

- Response and resolution tracking.

- Customer communication.

- Maintenance notices.

- Service history.
## **16.3 SLA architecture**
SLA configuration must support:

- Service availability targets.

- Incident priorities.

- Response targets.

- Resolution targets.

- Support hours.

- Escalation paths.

- Maintenance exclusions.

- SLA reporting.

Actual SLA commitments must be defined contractually and must reflect UTS's staffing, infrastructure and support capacity.
## **16.4 Platform monitoring**
Use external monitoring for OpsPilot itself.

Initial operational tooling:

- Prometheus.

- Grafana.

- Structured logs.

- Health endpoints.

- Uptime checks.

- Infrastructure alerts.

OpsPilot must not be the sole mechanism responsible for detecting its own outage.
## **16.5 Backup and disaster recovery**
Requirements:

- Automated database backups.

- Off-host backup copies.

- Defined retention.

- Backup integrity checks.

- Periodic restore tests.

- Documented recovery procedures.

- Recovery objectives.

- Access-controlled backup storage.
## **16.6 Cost and capacity management**
UTS must track:

- Hosting expenditure.

- Database costs.

- Storage.

- Bandwidth.

- AI provider usage.

- Notification costs.

- Payment processing fees.

- Support workload.

- Customer profitability.

Usage limits and subscription prices must be reviewed against real operating costs.
# **17. AI Engineering and Development Workflow**
AI tools will be used as engineering assistants across the project.

Responsibilities may be divided into:

- System architecture.

- Backend engineering.

- Frontend engineering.

- Database design.

- DevOps.

- AI engineering.

- QA.

- Security review.

- Documentation.

The development process must remain controlled.

For every feature:

1. Define the requirement.

2. Review the architecture.

3. Create implementation tasks.

4. Assign suitable AI coding assistance.

5. Inspect the generated changes.

6. Run tests.

7. Obtain independent review.

8. Correct defects.

9. Commit changes.

10. Update documentation and tracker.

The developer must understand and be able to explain the implementation.
## **17.1 Architecture Decision Records**
Important decisions must be documented in `docs/decisions/`.

Each ADR should include:

- ADR identifier.

- Date.

- Context.

- Problem.

- Options considered.

- Decision.

- Consequences.

- Status.

Initial ADRs:

- ADR-001: Modular monolith architecture.

- ADR-002: Multi-tenant data isolation.

- ADR-003: Python FastAPI backend.

- ADR-004: Next.js and TypeScript frontend.

- ADR-005: PostgreSQL primary database.

- ADR-006: Dual push/pull monitoring ingestion.

- ADR-007: Provider-independent AI architecture.

- ADR-008: Controlled automation and human approval.

- ADR-009: Provider-independent payment integration.

- ADR-010: Docker-based initial production deployment.
# **18. Development Roadmap**
Development must be sequential enough to protect quality, but practical enough to avoid spending months planning without building.
## **Phase 0 – Engineering Workstation**
Target: 24 November 2026.

Tasks:

- Inspect Windows and WSL2 environment.

- Verify Ubuntu development environment.

- Verify VS Code.

- Verify Git and GitHub.

- Verify Python.

- Verify Node.js and npm.

- Verify Docker.

- Inspect installed AI development tools.

- Configure project workspace.

- Document versions and setup.

Acceptance: A reproducible, working development environment with verified tooling.
## **Phase 1 – Engineering Foundation**
Tasks:

- Create GitHub repository.

- Establish monorepo.

- Create README.

- Create architecture documentation.

- Create initial ADRs.

- Establish coding standards.

- Establish Git workflow.

- Create initial project backlog.

- Document local environment.

Acceptance: Repository and engineering foundation ready for implementation.
## **Phase 2 – Application Foundation**
Tasks:

- Initialize FastAPI.

- Initialize Next.js.

- Configure TypeScript.

- Configure PostgreSQL.

- Configure SQLAlchemy.

- Configure Alembic.

- Implement application configuration.

- Implement structured logging.

- Implement basic health endpoints.

- Connect frontend and backend.

- Establish testing framework.

- Establish Docker Compose.

Acceptance: A running frontend, backend and database with tested connectivity.
## **Phase 3 – Multi-Tenant Identity and Access**
Tasks:

- Organization model.

- User model.

- Roles and permissions.

- Password hashing.

- Authentication.

- Session management.

- Tenant context.

- Backend authorization.

- Audit records.

- Cross-tenant security tests.

Acceptance: Secure organization-scoped authentication and authorization.
## **Phase 4 – Core Operations**
Tasks:

- Organization administration.

- Departments and teams.

- Asset inventory.

- Service management.

- Incident lifecycle.

- Problem management.

- Change management.

- Knowledge management.

- Backup records.

- Initial operational reporting.

Acceptance: Core IT operations workflows function end-to-end.
## **Phase 5 – Monitoring and Integrations**
Tasks:

- Monitoring data model.

- Integration credentials.

- Push ingestion endpoint.

- Event validation.

- Durable event persistence.

- Asynchronous processing.

- Event normalization.

- Duplicate prevention.

- Asset and service mapping.

- Prometheus pull connector.

- Alert correlation.

- Integration management interface.

- Client onboarding workflow.

- Integration templates.

Acceptance: An external monitoring source can securely submit events and OpsPilot can retrieve monitoring information from an authorized external system.
## **Phase 6 – AI Operations Assistant**
Tasks:

- Provider adapter.

- Model configuration.

- AI sessions.

- AI messages.

- Prompt templates.

- Knowledge ingestion.

- Embeddings.

- pgvector.

- Retrieval.

- Incident analysis.

- Read-only operational tools.

- AI usage metering.

- Permission checks.

- AI audit records.

Acceptance: AI can provide permission-aware, context-grounded operational assistance.
## **Phase 7 – Controlled Automation**
Tasks:

- Redis.

- Background worker.

- Job registry.

- Approved runbook definitions.

- Risk classification.

- Approval workflow.

- Execution records.

- Retry handling.

- Timeouts.

- Rollback controls.

Acceptance: Authorized and auditable automation operates within defined restrictions.
## **Phase 8 – Commercial and Payment Readiness**
Tasks:

- Product plans.

- Plan entitlements.

- Subscription records.

- Billing periods.

- Invoices.

- Payment abstraction.

- First payment gateway adapter.

- Hosted checkout.

- Payment verification.

- Webhook processing.

- Payment history.

- Manual payment review.

- Usage metering.

- Quota enforcement.

- Renewal processing.

- Grace periods.

- Suspension and reactivation.

- Commercial reporting.

Acceptance: A customer can select a plan, complete a verified payment, receive an active subscription and be restricted according to plan entitlements.
## **Phase 9 – Notifications and Managed Services**
Tasks:

- Email notifications.

- Notification preferences.

- Escalation policies.

- SMS integration.

- WhatsApp integration where commercially suitable.

- Support requests.

- SLA configuration.

- Customer communication.

- Managed-service reporting.

Acceptance: Customer notifications and support workflows function reliably.
## **Phase 10 – Security and Enterprise Hardening**
Tasks:

- Security review.

- Tenant isolation review.

- API security testing.

- Container hardening.

- Secrets management.

- Trivy scanning.

- Database access review.

- Payment security review.

- Audit review.

- Backup and restore testing.

- Operational policies.

Acceptance: Critical security and operational controls are validated.
## **Phase 11 – CI/CD and Infrastructure as Code**
Tasks:

- GitHub Actions.

- Automated tests.

- Container builds.

- Image registry.

- Terraform.

- Ansible.

- Nginx configuration.

- Environment separation.

- Staging deployment.

- Production deployment workflow.

- Rollback validation.

Acceptance: Reproducible deployment and release pipeline.
## **Phase 12 – Production Deployment**
Tasks:

- Production infrastructure.

- Domain and DNS.

- TLS.

- Firewall.

- Application deployment.

- Database deployment.

- Secrets.

- Backups.

- Monitoring.

- Logging.

- Payment production configuration.

- Initial customer onboarding.

- Production validation.

Acceptance: A functioning, secure, monitored production service.
## **Phase 13 – Advanced Commercial Capabilities**
Tasks:

- MSP management.

- White-label branding.

- Delegated administration.

- Advanced subscription plans.

- Additional payment gateways.

- Advanced usage billing.

- Enterprise integrations.

- Advanced SLA reporting.

- Customer self-service onboarding.

Acceptance: Advanced commercial and partner capabilities are operational.
## **Phase 14 – Kubernetes and Advanced Infrastructure**
Tasks:

- Local Kubernetes lab.

- Workloads.

- Services.

- ConfigMaps and Secrets.

- Ingress.

- Persistent storage.

- Helm.

- Health probes.

- Scaling.

- Recovery.

- Deployment strategies.

Acceptance: Demonstrable Kubernetes deployment and operational competence.
## **Phase 15 – Product Release and Portfolio**
Tasks:

- End-to-end testing.

- Security testing.

- Performance testing.

- Defect resolution.

- Documentation.

- Synthetic demonstration data.

- Production release.

- Product website.

- Technical case study.

- Architecture diagrams.

- Demonstration presentation.

Acceptance: OpsPilot is ready for commercial presentation, onboarding and continued operation.
# **19. Release Milestones**


| **Release** | **Scope** |
| :---: | :---: |
| 0.1 | Engineering foundation |
| 0.2 | Identity and multi-tenant foundation |
| 0.3 | Core operational management |
| 0.4 | Monitoring and external integrations |
| 0.5 | AI operations |
| 0.6 | Controlled automation |
| 0.7 | Commercial billing and payment integration |
| 0.8 | Managed services and enterprise hardening |
| 0.9 | Production deployment and operational validation |
| 1.0 | Initial commercial product release |
A release number is not a substitute for acceptance testing. Features may move between releases if engineering dependencies require it.
# **20. Project Deliverables and Progress Tracking**
The official project tracker will use verified progress only.

| **ID** | **Deliverable** | **Completion evidence** |
| :---: | :---: | :---: |
| D01 | AI-assisted workstation | Verified development tools |
| D02 | GitHub repository | Repository and Git workflow |
| D03 | Architecture documentation | Versioned architecture and ADRs |
| D04 | Monorepo | Working project structure |
| D05 | FastAPI backend | Tested API |
| D06 | Next.js frontend | Running frontend |
| D07 | PostgreSQL | Working database and migrations |
| D08 | Docker Compose | Reproducible local stack |
| D09 | CI workflow | Passing automated pipeline |
| D10 | Identity and tenant isolation | Authentication and isolation tests |
| D11 | Asset management | Tested asset CRUD |
| D12 | Incident management | Tested incident lifecycle |
| D13 | Monitoring and ingestion | Verified push/pull integrations |
| D14 | AI assistant | Grounded AI workflows |
| D15 | Controlled automation | Approved runbook execution |
| D16 | Terraform and Ansible | Reproducible infrastructure configuration |
| D17 | Kubernetes | Working deployment lab |
| D18 | Initial product release | Validated release |
| D19 | Subscription and billing | Working plan and subscription lifecycle |
| D20 | Payment integration | Verified payment transaction |
| D21 | Customer onboarding | Customer can be onboarded independently |
| D22 | Notifications and escalation | Tested notification workflows |
| D23 | Production deployment | Secure deployed environment |
| D24 | Post-deployment operations | Monitoring, backup, restore and support |
| D25 | MSP and white-label capability | Delegated multi-customer management |
Status values:

- Not Started.

- In Progress.

- Blocked.

- Completed.

A deliverable is not complete simply because a package has been installed or a code file has been created. Completion requires verification evidence.
# **21. Commercial and Operational Readiness Checklist**
Before commercial launch, verify:
### **Product**
- Core workflows function.

- Customer organizations can be created.

- Tenant isolation is tested.

- Monitoring integrations work.

- Incident management works.

- AI permissions are enforced.

- Automation safeguards are implemented.
### **Commercial**
- Subscription plans are configurable.

- Feature entitlements are enforced.

- Invoices are generated.

- Payment provider is approved and configured.

- Payment notifications are verified.

- Failed payments are handled.

- Manual payments are supported.

- Renewal and cancellation work.

- Usage limits are enforced.
### **Customer onboarding**
- Customer registration works.

- Organization administrator can be created.

- API credentials can be generated.

- Integration instructions are available.

- Assets can be registered.

- Monitoring connections can be tested.

- Customer documentation is available.
### **Production operations**
- TLS is enabled.

- Firewall is configured.

- Secrets are protected.

- Database is private.

- Backups are automated.

- Restoration is tested.

- External monitoring is operational.

- Deployment rollback is documented.

- Support processes are established.

- Platform costs are tracked.
### **Business readiness**
- Subscription terms are documented.

- Privacy policy is prepared.

- Terms of service are prepared.

- Data processing responsibilities are defined.

- Support arrangements are defined.

- SLA commitments are documented.

- Pricing is commercially validated.

- Payment and settlement arrangements are confirmed.
# **22. Product Governance and Future Development**
UTS retains ownership and control of the product architecture, source code, commercial strategy and release process.

The system must be designed for ongoing development.

Future enhancements may include:

- Additional monitoring integrations.

- More payment providers.

- Additional AI models.

- Local AI deployment options.

- Advanced infrastructure discovery.

- Enterprise identity integrations.

- Advanced network monitoring.

- MSP automation.

- More sophisticated incident correlation.

- Kubernetes infrastructure integrations.

- Mobile-friendly operational interfaces.

- Customer-specific deployment options.

New features must be introduced through documented requirements and architecture decisions.
# **23. Final Engineering Principles**
The following principles govern all OpsPilot development:

1. **Build a real product:** Every feature must contribute to an operational or commercial capability.

2. **Security from day one:** Tenant isolation and permission enforcement are foundational requirements.

3. **API-first:** Integrations must be possible without relying exclusively on the web interface.

4. **Monitoring-platform agnostic:** Support push and pull integrations.

5. **Commercially independent:** Subscription management must not depend on a single payment provider.

6. **AI with boundaries:** AI assists technical teams but does not receive unrestricted operational authority.

7. **Human approval for sensitive actions:** Production changes must be controlled.

8. **Document continuously:** Architecture, APIs, database changes and operational procedures must be maintained.

9. **Test before release:** Installation is not proof of operational readiness.

10. **Automate responsibly:** Build reproducible deployments and auditable workflows.

11. **Monitor the platform itself:** OpsPilot must have independent operational monitoring.

12. **Control costs:** Infrastructure, AI, storage and notification expenditure must be measurable.

13. **Avoid unnecessary complexity:** Introduce new technologies when the requirements justify them.

14. **Build professional evidence:** The project must demonstrate engineering competence that can be defended in technical interviews and used in UTS commercial work.

# **24. Final Product Definition**
UTS OpsPilot is a multi-tenant, AI-powered IT Operations and Infrastructure Management SaaS platform owned by Urodin Tech Systems.

It will enable organizations to connect their infrastructure, monitor services, manage incidents, access technical intelligence, automate approved operational tasks and measure IT performance.

UTS will monetize the platform through subscriptions, implementation, integrations, managed IT operations, enterprise licensing and MSP partnerships.

The system will be developed with a modular architecture, Python/FastAPI backend, Next.js/TypeScript frontend, PostgreSQL database, secure integration APIs, provider-independent AI and payment adapters, containerized deployment and automated DevOps workflows.

The completed product must be capable of being deployed, secured, monitored, maintained, upgraded and commercially operated by UTS.

**The final objective is not simply to build an application. It is to establish a production-grade software product and the engineering capability required to operate it as a technology business.**

**Document owner:** Urodin Tech Systems

**Product:** UTS OpsPilot

**Document ID:** UTS-OPS-SYS-001

**Version:** 2.0

**Status:** Consolidated development baseline



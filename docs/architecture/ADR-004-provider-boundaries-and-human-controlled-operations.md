# ADR-004: Isolate providers and keep production operations human-controlled

- **Status:** Accepted for foundation
- **Date:** 2026-11-24
- **Context:** OpsPilot anticipates AI and other external integrations, while provider choice may change. The initial release must not autonomously remediate production infrastructure.
- **Decision:** Define narrow application-owned interfaces for provider capabilities and implement provider-specific adapters behind them. Keep provider-specific request/response types out of core domain logic. Treat provider responses as untrusted; apply timeouts, bounded retries, and appropriate validation. Core non-AI capabilities must continue when an optional AI provider is unavailable. No autonomous production remediation, arbitrary command execution, or unattended infrastructure change is in scope for the initial release.
- **Options considered:** Call one provider directly throughout the application; introduce provider interfaces; build a general plugin/runtime framework.
- **Rationale:** A small interface limits vendor coupling without committing to a broad plugin framework. The operational boundary limits impact while identity, permissions, audit, and approval controls are immature.
- **Consequences:** Provider adapters need contract tests and safe configuration. AI requests may incur latency and cost; instrument usage without logging sensitive prompts by default. Future action-taking workflows require a separate ADR and explicit human approval design.
- **Risks:** An abstraction that mirrors one vendor may not be portable; keep interfaces capability-focused and small. Provider output may be incorrect or hostile; never treat it as authorization or execute it as a command.

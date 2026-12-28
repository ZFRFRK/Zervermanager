# Zervermanager — Long-Term Roadmap

**Status:** Strategic proposal  
**Scope:** Long-term direction beyond the immediate security, reliability, and core-interface roadmap  
**Planning horizon:** Multi-release; roughly 1–3+ years, depending on capacity and user demand  
**Release policy:** No calendar dates are promised. A stage should advance only when its prerequisites and acceptance criteria are met.

---

## 1. Product direction

Zervermanager should become a dependable, self-hosted Linux server-management tool that helps an administrator understand, configure, operate, protect, and recover a server from one coherent interface.

The long-term goal is not to become a cloud service, a full hosting provider, or an orchestration platform. It should remain **self-hosted and single-server-first**, with optional capabilities added only when they solve a real administration problem without making the core unnecessarily complicated.

### Product principles

1. **Safe by default.** Administrative access is protected, risky changes are explicit, and recovery is designed into important operations.
2. **Recoverability matters as much as setup.** A feature is not complete just because it can install or configure something; it should also explain how to back it up, restore it, update it, and remove it safely.
3. **One coherent product.** The web UI, terminal menu, CLI, and API should use the same underlying operations and report the same state.
4. **Self-hosted first.** No mandatory account, hosted control plane, or cloud dependency.
5. **Keep the project approachable.** Preserve the lightweight installation approach and avoid adding runtime dependencies without a clear benefit.
6. **Support what can be tested.** Compatibility claims must match automated or repeatable testing.
7. **Expand deliberately.** New integrations and advanced features must not weaken existing server-management workflows.

---

## 2. Long-term outcomes

By the end of this roadmap, Zervermanager should aim to provide:

- A consistent and documented management API used by every interface.
- A dependable operation system for previews, progress, validation, locking, logging, and recovery.
- A backup and restore workflow that clearly covers the data users expect it to protect.
- Useful monitoring and notifications without requiring a hosted service.
- Clearly defined and tested operating-system support.
- A maintained app catalogue and a safe, versioned way to add integrations.
- Optional multi-server visibility without making a central service mandatory.
- Repeatable releases, upgrade paths, documentation, and a sustainable maintenance process.

These are strategic outcomes, not a promise that every possible feature will be implemented.

---

## 3. Roadmap stages

## Stage 0 — Complete the foundation roadmap

**Purpose:** Establish the minimum trust and reliability required for future expansion.

This stage is the prerequisite for the longer-term work. It overlaps with the separate near-term roadmap and should not be treated as a second list of immediate features.

- [ ] Enforce authentication and authorization consistently across the web UI and API.
- [ ] Remove or consolidate obsolete and overlapping authentication paths.
- [ ] Define one clear policy for browser sessions, CSRF protection, and terminal access.
- [ ] Ensure dangerous operations use preflight checks, explicit confirmation, and appropriate recovery.
- [ ] Expand automated tests for rejected requests, failed operations, partial changes, and rollback.
- [ ] Complete the firewall rules table and safe rule-management workflow.
- [ ] Make installation and updates recoverable.
- [ ] Establish a tested baseline for the primary Debian and Ubuntu releases.

**Exit criteria:** Administrative access is protected by one documented security model; important operations have tested failure handling; and the primary supported OS versions have repeatable installation and smoke tests.

## Stage 1 — Unify the platform and management API

**Purpose:** Make every interface a consistent front end to the same management capabilities.

### 1.1 Establish a shared operation layer

- [ ] Define a common operation contract: input validation, preflight, preview, apply, verification, result, and recovery information.
- [ ] Move duplicated business logic out of individual HTTP handlers and interface-specific code.
- [ ] Make CLI commands, terminal menus, and web actions call the same operation functions.
- [ ] Standardise success, warning, and failure results.
- [ ] Give each operation a stable identifier and structured audit record.
- [ ] Define which operations are read-only, reversible, or destructive.

### 1.2 Stabilise the API

- [ ] Publish a versioned API, beginning with a documented `/api/v1` contract when the existing routes are ready to be consolidated.
- [ ] Standardise request validation, response schemas, error codes, and pagination where needed.
- [ ] Add API capability discovery so the UI can identify available features and platform limitations.
- [ ] Document authentication, authorization, CSRF, rate limits, and expected permissions.
- [ ] Define a deprecation policy before changing public API behaviour.
- [ ] Add contract tests for every documented endpoint.

### 1.3 Improve internal boundaries

- [ ] Separate platform detection, service operations, data validation, and interface presentation.
- [ ] Keep distribution-specific commands and configuration paths behind platform helpers.
- [ ] Define stable internal interfaces between modules.
- [ ] Remove stale documentation and duplicated or abandoned code paths.
- [ ] Add module-level tests that do not require a full server installation wherever practical.

**Exit criteria:** The same action produces the same result regardless of whether it is started from the CLI, terminal menu, or web UI. The API is documented, versioned, and covered by contract tests.

## Stage 2 — Complete server data protection and recovery

**Purpose:** Make backup and restoration a complete, understandable server lifecycle feature.

The current README distinguishes scheduled system backups from per-app data backups and notes that file shares are not included in scheduled backups. Long-term backup work should close these gaps deliberately rather than imply that one backup command already protects every kind of data.

### 2.1 Define backup coverage

- [ ] Provide a clear inventory of included and excluded data for every backup type.
- [ ] Add configurable backup coverage for Docker application data and volumes.
- [ ] Add optional backup coverage for Samba/NFS share data.
- [ ] Include Zervermanager's own configuration and state needed to restore its management environment.
- [ ] Warn clearly when a service or data location is not covered.
- [ ] Allow users to select backup sets rather than silently making large assumptions about disk usage.

### 2.2 Make backups verifiable

- [ ] Add archive integrity checks and backup manifests.
- [ ] Record backup timestamp, version, included paths, databases, app data, and result.
- [ ] Detect incomplete backups and preserve the last known-good backup.
- [ ] Provide retention policies by count, age, and storage limits.
- [ ] Add optional encryption for backups stored away from the server.
- [ ] Show backup size, destination, last successful run, and next scheduled run.

### 2.3 Make restoration a first-class workflow

- [ ] Add a restore inspection screen that previews the contents and affected services.
- [ ] Validate archive paths and metadata before extraction.
- [ ] Support selective restoration of sites, databases, app data, configuration, and shares.
- [ ] Take a pre-restore snapshot or backup where feasible.
- [ ] Verify services after restoration and report anything that still needs attention.
- [ ] Document and test a full recovery onto a clean replacement server.
- [ ] Add regular restore drills to the release test process.

### 2.4 Add remote backup destinations

- [ ] Start with a simple remote destination model that does not require a Zervermanager cloud account.
- [ ] Evaluate SSH/SFTP and S3-compatible object storage as optional destinations.
- [ ] Support retention and pruning on the remote destination without deleting the last valid copy.
- [ ] Make credentials and encryption keys separately manageable from backup archives.
- [ ] Test recovery when the original server is completely unavailable.

**Exit criteria:** Users can see exactly what is protected, detect damaged or incomplete backups, restore selected data, and demonstrate recovery onto a clean system. Remote backup is optional and independently testable.

## Stage 3 — Operational intelligence and automation

**Purpose:** Move from a collection of management screens toward a useful day-to-day server operations tool.

### 3.1 Build a dependable job system

- [ ] Track long-running operations as jobs with queued, running, succeeded, failed, and cancelled states.
- [ ] Show progress, current step, output, start time, duration, and final result.
- [ ] Persist enough job history to investigate failures after a browser disconnect or service restart.
- [ ] Prevent conflicting operations with resource-aware locks.
- [ ] Allow cancellation only for operations that define safe cancellation behaviour.
- [ ] Resume or offer recovery for interrupted jobs when the operation is safe to resume.
- [ ] Keep a clear link between a job, its audit events, snapshots, and incidents.

### 3.2 Improve monitoring

- [ ] Establish configurable thresholds for disk, memory, CPU load, service availability, and backup health.
- [ ] Distinguish a warning from a critical condition and avoid noisy repeated alerts.
- [ ] Show service history and incident timelines, not just the current status.
- [ ] Add checks for certificate expiry, failed scheduled jobs, database availability, and Docker app health.
- [ ] Make checks explain what they tested and what they could not verify.
- [ ] Keep monitoring lightweight and make collection intervals configurable.

### 3.3 Improve notifications and maintenance

- [ ] Standardise notification events and severity levels.
- [ ] Keep existing ntfy, Discord, and Slack integrations consistent with the same event model.
- [ ] Add delivery status and rate limiting so failed notifications do not create alert storms.
- [ ] Add maintenance windows and notification muting.
- [ ] Make scheduled maintenance visible and reviewable before activation.
- [ ] Provide a maintenance summary showing changes made and checks completed.

### 3.4 Add safe automation

- [ ] Allow users to schedule supported maintenance tasks, not arbitrary unreviewed shell scripts by default.
- [ ] Provide preview and confirmation for automation that changes server state.
- [ ] Add policy controls for automatic security updates, service restarts, cleanup, and backup retention.
- [ ] Keep an audit trail for automated actions and identify which policy triggered them.
- [ ] Make automation easy to disable from a local recovery path.

**Exit criteria:** Long-running tasks remain observable after disconnects, monitoring produces actionable incidents, and automation is auditable, configurable, and safe to stop.

## Stage 4 — Platform portability and compatibility

**Purpose:** Expand OS support without scattering distribution-specific behaviour throughout the codebase.

### 4.1 Finish the primary support matrix

- [ ] Keep Debian and Ubuntu Server as the primary supported platforms.
- [ ] Define exact supported releases and a support policy for each.
- [ ] Test clean install, update, core services, backups, and uninstall for every supported release.
- [ ] State clearly when a feature is unavailable or behaves differently on a platform.
- [ ] Remove unsupported releases from the supported list when they reach end of support and cannot be maintained safely.

### 4.2 Add a platform adapter layer

- [ ] Abstract package management, service management, firewall management, network configuration, and supported paths.
- [ ] Keep Debian/Ubuntu implementations stable before adding another distribution family.
- [ ] Add feature detection rather than relying only on distribution names or version strings.
- [ ] Make unsupported combinations fail clearly before changing the system.

### 4.3 Add RHEL-family support

- [ ] Evaluate Rocky Linux and AlmaLinux as the first RHEL-compatible targets.
- [ ] Implement and test DNF package operations.
- [ ] Support the appropriate firewall and network configuration tools for each target.
- [ ] Test SELinux-enabled installations and document any required policy handling.
- [ ] Validate web, DNS, mail, database, Docker, backup, and recovery workflows before advertising feature parity.

### 4.4 Consider additional architectures

- [ ] Evaluate ARM64 support after x86_64 support is stable.
- [ ] Check availability of required packages and third-party tools on ARM64.
- [ ] Publish architecture-specific limitations instead of assuming feature parity.

**Exit criteria:** Every advertised distribution and architecture has a published test level, and platform-specific operations are implemented through maintainable adapters.

## Stage 5 — App catalogue and controlled extensibility

**Purpose:** Improve integrations without turning the project into an unsafe script launcher or an unmaintainable plugin marketplace.

### 5.1 Mature the built-in app catalogue

- [ ] Give every app a maintained definition with supported version, ports, volumes, dependencies, health check, and update behaviour.
- [ ] Show where persistent data is stored and whether it is included in backups.
- [ ] Add pre-update backup and post-update health checks where appropriate.
- [ ] Explain upgrade-breaking changes before applying them.
- [ ] Provide tested uninstall behaviour that distinguishes removing an app from deleting its data.
- [ ] Keep app definitions reviewable and version-controlled.

### 5.2 Define an integration format

- [ ] Create a declarative format for app metadata and supported lifecycle operations.
- [ ] Validate definitions before they can be installed.
- [ ] Restrict what an integration can read or modify.
- [ ] Require explicit review for commands that run with elevated privileges.
- [ ] Add compatibility and security checks for third-party definitions.

### 5.3 Consider a plugin system only when justified

- [ ] First prove that the internal module and API boundaries are stable.
- [ ] Define plugin permissions, version compatibility, installation, updates, and removal.
- [ ] Keep plugins disabled by default until explicitly installed and approved.
- [ ] Prevent plugins from silently gaining unrestricted root access through the management UI.
- [ ] Publish a small reference integration and a review policy before accepting community plugins.

**Exit criteria:** Built-in apps have reliable lifecycle and data-handling behaviour. Any extension mechanism has an explicit security model and cannot bypass core authorization or audit controls.

## Stage 6 — Optional multi-server and team capabilities

**Purpose:** Support users who grow from one server to a small group of servers without forcing every installation to depend on a central controller.

This is an optional expansion, not a requirement for the core product. It should begin only after the single-server experience, API, authentication, and job system are mature.

### 6.1 Multi-server visibility first

- [ ] Explore an optional overview that can display the health and version of several independent Zervermanager installations.
- [ ] Keep each server independently manageable if the overview is offline.
- [ ] Use explicit pairing and mutual authentication between machines.
- [ ] Start with read-only status and inventory before allowing remote changes.
- [ ] Make connection state, permissions, and last contact visible.

### 6.2 Remote operations, only if needed

- [ ] Define a narrow remote-operation protocol rather than exposing an unrestricted remote shell.
- [ ] Require per-server authorization and explicit confirmation for destructive actions.
- [ ] Preserve local audit logs and correlate remote job IDs with the overview.
- [ ] Support revoking a paired server immediately.
- [ ] Test controller compromise, network partition, stale credentials, and partial fleet updates.

### 6.3 Team accounts and permissions

- [ ] Add multiple administrator accounts only after session isolation and terminal isolation are complete.
- [ ] Define roles around concrete capabilities, such as read-only, service operator, backup operator, and administrator.
- [ ] Require stronger confirmation for highly destructive actions.
- [ ] Record the responsible account for manual and automated operations.
- [ ] Provide session expiry, revocation, and account recovery procedures.

**Exit criteria:** Multi-server features are entirely optional, servers remain locally manageable, and team permissions are enforced by the backend rather than only hidden in the UI.

## Stage 7 — Release quality and project sustainability

**Purpose:** Make Zervermanager maintainable as the codebase and user base grow.

### 7.1 Release engineering

- [ ] Define release channels, such as stable and preview, without making preview builds the default.
- [ ] Automate linting, unit tests, integration tests, and supported-OS smoke tests.
- [ ] Test upgrades from the previous stable release, including migration and rollback.
- [ ] Generate release notes from reviewed changes and document breaking changes.
- [ ] Sign published release artifacts or provide a verifiable release checksum and provenance process.
- [ ] Establish a security-fix process for vulnerable dependencies and supported releases.

### 7.2 Documentation

- [ ] Maintain one canonical installation guide and one canonical upgrade guide.
- [ ] Document the security model and recommended network exposure.
- [ ] Add task-focused guides for common operations and recovery scenarios.
- [ ] Keep API documentation generated or tested against the implementation where practical.
- [ ] Publish a compatibility matrix and feature limitations.
- [ ] Add troubleshooting guides based on real failure modes.

### 7.3 Contribution and maintenance

- [ ] Add a contribution guide with coding, testing, and review expectations.
- [ ] Define issue templates for bugs, feature requests, and security reports.
- [ ] Document how to report vulnerabilities privately.
- [ ] Set expectations for supported releases and end-of-life notices.
- [ ] Keep a public record of major architectural decisions.
- [ ] Review project scope regularly to prevent maintenance burden from outgrowing capacity.

**Exit criteria:** Releases are repeatable and verifiable, supported versions have a clear maintenance status, and contributors can understand how to test and safely change the project.

---

## 4. Features to treat as optional research

These ideas may be useful eventually, but they should not become commitments until the core product proves a need for them.

- **Mobile companion or installable PWA:** Only if the responsive web UI cannot provide a good mobile administration experience.
- **Public cloud-provider integrations:** Consider only for concrete provisioning or backup needs; do not require a cloud account to use Zervermanager.
- **Configuration templates:** Useful for repeatable server setups, but should be built on the shared operation and validation system.
- **External identity providers:** Consider after multi-user support exists and local recovery remains possible.
- **A public integration catalogue:** Consider only after plugin review, signing, permissions, and maintenance ownership are solved.
- **Remote agent:** Research only if optional multi-server management becomes a real user need; do not introduce an always-connected agent pre-emptively.

---

## 5. Explicit non-goals

Unless the project's direction changes after deliberate review, Zervermanager should not aim to become:

- A hosted SaaS control plane that requires an online account.
- A replacement for Kubernetes or a general-purpose container orchestrator.
- A complete commercial hosting billing and customer-management platform.
- A general arbitrary-command automation framework with unrestricted root execution.
- A promise of feature parity across every Linux distribution.
- A plugin marketplace before there is a sustainable review and security process.

These boundaries help keep the project manageable and preserve its identity as a practical server-management tool.

---

## 6. How to prioritise future work

Evaluate proposed features against these questions before adding them to the roadmap:

1. Does it solve a real server-administration problem for the intended self-hosted audience?
2. Does it make an existing workflow safer, more understandable, or more recoverable?
3. Can it use the shared operation layer instead of introducing a separate implementation path?
4. Can it be tested on the supported operating systems?
5. Can the project maintain it after the initial implementation?
6. Does it introduce new security or data-loss risks, and can those risks be controlled?
7. Is it worth the additional dependencies and complexity?

Prefer improvements to security, backup coverage, recovery, and consistency over adding another service integration simply to increase the feature count.

---

## 7. Suggested long-term sequence

The order below is more important than dates:

1. Complete the near-term security and reliability roadmap.
2. Consolidate the operation layer, API, and internal architecture.
3. Complete backup coverage and prove full restoration.
4. Add durable jobs, monitoring history, and safe automation.
5. Formalise OS support and add RHEL-family support through platform adapters.
6. Mature the app catalogue and introduce controlled extensibility only if needed.
7. Research optional multi-server visibility and team permissions.
8. Strengthen release engineering, documentation, and maintenance practices continuously.

Stages can overlap where work is independent, but later capabilities should not bypass the security, testing, and recovery requirements of earlier stages.

---

## 8. Current project context

This roadmap builds on the project as documented in the published `main` branch. The README describes a Debian/Ubuntu server manager with a browser UI, terminal menu, CLI, web API, app catalogue, service management, monitoring, backup, Minecraft, and NAS features. It also documents limits in the current backup coverage and lists RHEL-family support as planned.

Useful source documents:

- [README](https://github.com/ZFRFRK/Zervermanager/blob/main/README.md)
- [Code layout](https://github.com/ZFRFRK/Zervermanager/blob/main/docs/ARCHITECTURE.md)
- [Web API paths](https://github.com/ZFRFRK/Zervermanager/blob/main/docs/WEB_API.md)
- [Authentication module](https://github.com/ZFRFRK/Zervermanager/blob/main/zm/auth.py)
- [Web server](https://github.com/ZFRFRK/Zervermanager/blob/main/zm/webserver.py)
- [Web API helpers](https://github.com/ZFRFRK/Zervermanager/blob/main/zm/webapi.py)
- [Terminal implementation](https://github.com/ZFRFRK/Zervermanager/blob/main/zm/terminal.py)
- [Backup implementation](https://github.com/ZFRFRK/Zervermanager/blob/main/zm/backups.py)

**Important:** This is a strategic proposal based on a static review of the published source and documentation. It is not a completed security audit, a test report, or a commitment to specific release dates. Re-check the current implementation and user demand before converting any item into a GitHub milestone.

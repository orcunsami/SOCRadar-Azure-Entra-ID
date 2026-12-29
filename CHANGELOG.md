# Changelog

All notable changes to the SOCRadar Entra ID Integration for Microsoft Sentinel
are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added

- **`IncidentMode` (`None` | `AlertBacked` | `Direct`).** `AlertBacked` creates three
  scheduled analytics rules (Botnet, PII, VIP) and a labeling automation rule, so the
  incidents have an alert behind them and show in the Microsoft Defender portal; the
  Function App needs no Microsoft Sentinel role. `Direct` is the previous incident `PUT`,
  which Microsoft documents as not synchronized to Defender. `None` is the default and
  changes nothing. `EnableCreateIncident` is deprecated: `true` means `Direct` when
  `IncidentMode` is `None`. The rules are deployed in every mode and enabled only for
  `AlertBacked`, so a redeploy with another mode turns them off.

### Fixed

- A lookup that Graph did not answer, or a tenant that could not be asked, is
  `lookup_failed` instead of `not_found`.
- The SOCRadar alarm is not resolved for a finding whose action failed. One alarm carries
  many findings: it is resolved once, after all of them, and stays open if any of them
  failed, was capped or could not be checked. A missing `SecurityGroupId` and a partly
  completed MFA reset (`force_mfa_rereg_partial_failed`) count as failed.
- Alarms are closed after all accounts, with what is left of the per-run action ceiling.
  If one window needs more than 250 actions and alarm closes (5 runs of 50), alarms still
  waiting when it is given up stay open and are not retried; with 250 or more actions on
  accounts alone, none is closed. Close them in SOCRadar.
- A tenant listed twice is asked once.
- `entra_account_enabled` was always `true`: the lookup now asks Graph for `accountEnabled`.
- **VIP findings now raise incidents in `AlertBacked`.** The VIP API sends no `email` field, and the
  rule dropped every such row. It now identifies a row by `email`, else `keyword`, else `vip_name`.
  Entra ID lookup, actions and `Direct` incidents are still not applied to VIP findings.

- **A deployment pointed at a workspace that does not exist no longer leaves a
  half install behind.** Measured on the previous template: `CreateWorkspace=false`
  with a misspelled `WorkspaceName` returned `Failed` and left **11 resources**
  standing, among them a running Function App and its storage account. The install
  now stops in its first step, `precheck-workspace-exists`, and creates nothing.
- **Cross-resource-group installs never worked.** With the workspace in another
  resource group, the four `SOCRadar_*_CL` tables were addressed in the deployment's
  own resource group and failed with `ParentResourceNotFound` — again leaving 11
  resources behind. The tables are now created by a module scoped to the workspace's
  resource group.

### Changed

- `CreateWorkspace` defaults to `false`: a misspelled `WorkspaceName` now fails in
  `precheck-workspace-exists` instead of creating a second, empty workspace. Pass
  `CreateWorkspace=true` for a greenfield install.
- The first-run step checks the SOCRadar API key before the package download. A key
  the server rejects (HTTP 401) fails the deployment with a message naming the key.
  Every failure message of the deployment scripts now goes to stderr, the only stream
  the portal shows in its error banner.
- `SkipFicCreation` defaults to `true`: reusing an App Registration finishes
  clean and the federated credential is added afterwards with the
  `ficCommandToRun` output. `false` (a script adds it) needs
  `Application.ReadWrite.OwnedBy`; see *Reusing an existing App Registration*.

## [1.0.0] — 2026-05-14

Initial public release.

### Added

- **Three SOCRadar source pollers** — Botnet Data v2, PII Exposure v2, and VIP
  Protection v2. Configurable via `EnableBotnetSource`, `EnablePiiSource`,
  `EnableVipSource` ARM parameters.
- **Microsoft Entra ID lookup** via Microsoft Graph for every leaked
  credential, with secretless authentication using User-Assigned Managed
  Identity + Federated Identity Credential against the customer App
  Registration.
- **Multi-tenant lookup** from a single Function App deployment.
  `EntraIdTenantIds` accepts a comma-separated list of tenant IDs; each
  leaked credential is tried against every configured tenant in order,
  first match wins, and the matched tenant is recorded as
  `entra_tenant_id` on every Log Analytics record. Falls back to the
  legacy `EntraIdTenantId` (single tenant) when the CSV is empty.
- **Verified-domain allowlist** — optional `EntraIdVerifiedDomains`
  comma-separated parameter scoped to the Entra verified domains attached
  to the customer's tenant (e.g. `acme.com,acme.io,acme.onmicrosoft.com`).
  When set, only records whose email domain matches one of these is
  forwarded to Microsoft Graph; others land in LAW with
  `entra_status="skipped_domain_allowlist"` (audit only, no action).
  Saves Graph quota and reduces audit noise on cross-domain SOCRadar
  matches. Empty by default — leaves v1.0 default behavior unchanged.
  Case-insensitive exact match, no subdomain wildcards. One allowlist
  applies to every tenant in a multi-tenant deployment.
- **Seven configurable remediation actions** in Entra ID — revoke sessions,
  add to quarantine group, remove from group, force password change,
  disable account, enable account, force MFA re-registration, confirm
  compromised in Identity Protection. All independently toggleable; only
  the Microsoft Graph permissions needed for the enabled actions have
  to be consented.
- **DCR-based Logs Ingestion** to four Sentinel custom tables —
  `SOCRadar_Botnet_CL`, `SOCRadar_PII_CL`, `SOCRadar_VIP_CL`,
  `SOCRadar_EntraID_Audit_CL`. Replaces the deprecated HTTP Data
  Collector API.
- **Four workbooks** — Botnet Data, PII Exposure, VIP Protection, and a
  combined operational dashboard. Each includes a `TenantId` dropdown
  parameter that filters every panel and a "Tenant Breakdown" panel
  summarising records per tenant.
- **SOCRadar alarm auto-resolve** — toggleable via `EnableResolveAlarm`.
- **Microsoft Sentinel incident creation** — toggleable via
  `EnableCreateIncident` for severity-tagged incidents on confirmed
  compromises.
- **Per-tenant 403 dropout** — if a tenant returns three consecutive 403s
  during a run (admin consent missing or revoked), it is removed from
  the lookup map for the remainder of that run. Healthy tenants
  continue to function.
- **Pagination resume with no-data-loss** — heavy backlogs are drained
  across multiple timer cycles. The `MAX_PAGES_PER_RUN` cap exits the
  fetcher gracefully and the checkpoint records the last drained page;
  the next run resumes from there.
- **Per-source + per-employee time budget** — guarantees the function
  exits cleanly within the 10 minute Linux Consumption hard timeout.
- **Documentation**:
  - `README.md` — Quick Deploy with single-tenant and multi-tenant
    examples.
  - `production/README.md` — full parameter reference.
  - `production/docs/multi-tenant-setup.md` — onboarding flow for
    holding companies / M&A scenarios, including the admin consent URL
    pattern and per-tenant SP verification.
  - `production/docs/troubleshooting.md` — diagnosis recipes for
    `AADSTS70001`, `AADSTS700016`, `consent_revoked` lifecycle events,
    empty workbook TenantId dropdown, etc.
- **Idempotent release workflow** — if the `vX.Y.Z` tag is pushed after
  a manual release was created, the workflow uploads the freshly built
  `FunctionApp.zip` with `--clobber` instead of failing.

### Notes

- Customer-facing app version: **1.0.0**.
- Content Hub Solution version: **3.0.0** (Microsoft V3 tool minimum —
  a separate namespace from the app version).
- `FunctionApp.zip` bundles production code + Python dependencies for
  Linux x86_64 (`manylinux2014`). Available at
  `https://github.com/orcunsami/SOCRadar-Azure-Entra-ID/releases/download/v1.0.0/FunctionApp.zip`.

[1.0.0]: https://github.com/orcunsami/SOCRadar-Azure-Entra-ID/releases/tag/v1.0.0

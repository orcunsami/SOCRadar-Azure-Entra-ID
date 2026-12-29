# SOCRadar Entra ID Integration for Microsoft Sentinel

Pulls leaked employee credentials from SOCRadar (Botnet, PII Exposure, VIP Protection) and takes automated remediation actions in Microsoft Entra ID. All findings are written to Microsoft Sentinel custom tables.

## Deploy

[![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Forcunsami%2FSOCRadar-Azure-Entra-ID%2Fmaster%2Fproduction%2Fazuredeploy.json)

1. Click **Deploy to Azure** above
2. Fill the form (see [Parameters](#parameters)). For a first install without an existing workspace, set `CreateWorkspace` to `true`
3. Click **Review + create** → **Create**
4. When deployment completes, grant admin consent for the App Registration:
   - Open the Azure portal → **Microsoft Entra ID** → **App registrations**
   - Open the newly created **SOCRadar Entra ID Integration** App Registration
   - **API permissions** → **Grant admin consent for [your tenant]** → confirm

That's it. The Function App starts polling SOCRadar on its next timer cycle (default: every 6 hours).

> **Tip:** If the user performing the deployment is a **Global Administrator** or **Privileged Role Administrator**, set `GrantAdminConsent=true` in the form. ARM will grant consent automatically and step 4 is skipped — fully zero-touch deployment. Application Administrator and Cloud Application Administrator cannot consent to Microsoft Graph application permissions, so they cannot use this switch.

## Required Permissions

| Deployer's Entra ID role | Post-deploy experience | Form switches |
|--------------------------|------------------------|---------------|
| **Global Admin** or **Privileged Role Admin** | 🟢 Zero steps — App Reg + FIC + admin consent all inline | `GrantAdminConsent=true` |
| **Application Admin** or **Cloud App Admin** | 🟡 Creates the App Reg but cannot consent to Graph application permissions; a Global Admin / Privileged Role Admin does the consent click afterwards | defaults |
| **No admin role** | 🔴 Fallback only — contact SOCRadar | reuse path |

Azure side: **Contributor** (not Owner) on the target subscription / resource group is enough. For an existing workspace in another RG, the deployer also needs Contributor on that RG.

## Capabilities

- **3 SOCRadar sources** — Botnet Data, PII Exposure, VIP Protection. Configurable polling (default 6h) + initial lookback (default 30 days, max 365).
- **Multi-tenant + multi-domain** — `EntraIdTenantIds` CSV queries N tenants from one deployment; optional `EntraIdVerifiedDomains` CSV gates Graph lookups to in-scope domains only (cross-domain matches land in LAW with `entra_status="skipped_domain_allowlist"`, no Graph call).
- **11 togglable remediation actions** — revoke session (default on), force password change, disable/enable account, force MFA re-registration, add/remove from quarantine group, mark confirmed compromised, create Sentinel incident, resolve SOCRadar alarm, ROPC validation. High-impact actions default off.
- **4 LAW tables** via DCR-based ingestion (`SOCRadar_Botnet_CL`, `SOCRadar_PII_CL`, `SOCRadar_VIP_CL`, `SOCRadar_EntraID_Audit_CL`) + **4 Sentinel workbooks** with multi-tenant filter.
- Text longer than 30,000 characters is cut in the tables and ends with `...[truncated]`.
- **Secretless auth** — Workload Identity Federation (UAMI → FIC → App Reg). No client secrets, no key rotation.
- **Resilience** — per-tenant 403 dropout, per-employee + per-source time budgets, pagination resume across function timeouts, App Insights tracing, lifecycle events on `consent_revoked`.

## Parameters

### Required

| Parameter | Description |
|-----------|-------------|
| `WorkspaceName` | Name of the Log Analytics workspace. It has to exist already, unless you set `CreateWorkspace` to `true` |
| `SocradarApiKey` | Your SOCRadar Platform API key |
| `SocradarCompanyId` | Your SOCRadar Company ID |

### Sources (what to monitor)

| Parameter | Default | Description |
|-----------|---------|-------------|
| `EnableBotnetSource` | `true` | Botnet Data v2 — credentials from botnet logs |
| `EnablePiiSource` | `true` | PII Exposure v2 — credentials from data breaches |
| `EnableVipSource` | `false` | VIP Protection v2 — VIP user exposures |

### Actions (what to do when a match is found in Entra ID)

| Parameter | Default | Description |
|-----------|---------|-------------|
| `EnableUserLookup` | `true` | Look up leaked identity in Entra ID before taking action |
| `EnableRevokeSession` | `true` | Revoke all active sign-in sessions |
| `EnableAddToGroup` | `false` | Add user to a quarantine security group (requires `SecurityGroupId`; without it the action is skipped and `add_to_group_no_group_configured` is recorded) |
| `SecurityGroupId` | (empty) | Object ID of the quarantine security group |
| `EnableRemoveFromGroup` | `false` | Remove user from a security group |
| `EnablePasswordChange` | `false` | Force password change at next sign-in |
| `EnableDisableAccount` | `false` | Disable the user account (high impact) |
| `EnableEnableAccount` | `false` | Re-enable previously disabled accounts |
| `EnableForceMfaReregistration` | `false` | Delete all non-password MFA methods to force re-registration (high impact) |
| `EnableConfirmRisky` | `false` | Mark user as confirmed compromised in Identity Protection (requires Entra ID P1/P2) |
| `EnableResolveAlarm` | `false` | Mark the SOCRadar alarm as RESOLVED when remediation succeeds |
| `IncidentMode` | `None` | `None`: no incident. `AlertBacked`: three scheduled analytics rules raise an alert and an incident per finding; the incidents show in the Microsoft Defender portal and the Function App needs no Microsoft Sentinel role. `Direct`: the Function App creates each incident through the Microsoft Sentinel incidents API; those incidents are **not visible in the Microsoft Defender portal**. See [Incidents and the Microsoft Defender portal](#incidents-and-the-microsoft-defender-portal) |
| `EnableCreateIncident` | `false` | Deprecated, use `IncidentMode`. `true` counts as `IncidentMode=Direct` when `IncidentMode` is `None`; an explicit `AlertBacked` or `Direct` wins |
| `EnableROPC` | `false` | Check the leaked password with a real sign-in (ROPC). It can lock the account and appears in sign-in logs. Turn on **Allow public client flows** on the App Registration by hand; the template does not |
| `EnableLogPlaintextPassword` | `false` | Write plaintext passwords to the LAW tables (not recommended) |

### Polling

| Parameter | Default | Description |
|-----------|---------|-------------|
| `PollingIntervalHours` | `6` | How often the Function App polls SOCRadar |
| `InitialStartDate` | (empty) | First-fetch date, `YYYY-MM-DD`. Takes priority over `InitialLookbackMinutes` |
| `InitialLookbackMinutes` | `43200` | Lookback window for the first run (default: 30 days). Set higher (e.g. `129600` = 90 days) for initial backlog import. |
| `MaxPagesPerRun` | `50` | Pagination cap per run |
| `RunOnStartup` | `true` | Run an immediate poll after deployment instead of waiting for the first timer cycle |

### Advanced (optional)

| Parameter | Default | Description |
|-----------|---------|-------------|
| `EntraIdClientId` | (empty) | Client ID of an existing, already consented App Registration to reuse. Empty = the template creates one (see [Reusing an existing App Registration](#reusing-an-existing-app-registration)) |
| `CreateAppRegistration` | derived | `true` when `EntraIdClientId` is empty. Normally not set by hand |
| `GrantAdminConsent` | `false` | Grant the Graph application permissions inline. Needs a Global Administrator or Privileged Role Administrator; only applies when the template creates the App Registration |
| `PackageUri` | release `v1.0.0` `FunctionApp.zip` | Zip the deployment script stages for the Function App. An installation keeps the package it was installed with |
| `EntraIdTenantId` | (current subscription tenant) | Target Microsoft Entra ID tenant ID. Leave empty to auto-detect. |
| `EntraIdTenantIds` | (empty) | Comma-separated tenant IDs for multi-tenant monitoring (MSSP / holding scenarios). When set, overrides `EntraIdTenantId`. |
| `EntraIdVerifiedDomains` | (empty) | Optional comma-separated allowlist of verified domains attached to the tenant (e.g. `acme.com,acme.io,acme.onmicrosoft.com`). When set, only emails on these domains are looked up in Microsoft Graph; others land in LAW with `entra_status=skipped_domain_allowlist`. Leave empty to query every record (v1.0 behavior). Exact match, case-insensitive, no subdomain wildcards. |
| `WorkspaceLocation` | (deployment region) | Region for the Log Analytics workspace |
| `WorkspaceResourceGroup` | (current RG) | Resource group of the workspace (for cross-RG deployments) |
| `CreateWorkspace` | `false` | Set `true` to create a new Log Analytics workspace with `WorkspaceName`. At the default `false` the deployment attaches to an existing workspace and stops in its first step if `WorkspaceName` is not there, so a misspelled name never creates a second workspace. Only applies when `WorkspaceResourceGroup` is empty. The workspace resource states no workspace-level settings, so setting this `true` by mistake against an existing workspace never touches its pricing tier, retention or daily cap. |
| `HostingPlanSku` | `Y1` | App Service Plan SKU. `Y1` = Consumption (best-effort timer). `B1` = Basic with Always-On (recommended for production reliability). `EP1` = Elastic Premium. |
| `SkipFicCreation` | `true` | Reuse path only (`EntraIdClientId` set). `true`: the deployment leaves the App Registration alone and you add the federated credential afterwards with the `ficCommandToRun` output. That step is required, not optional - without the credential the Function App cannot get a Graph token. `false`: a deployment script adds it, which needs the deployment identity to hold `Application.ReadWrite.OwnedBy` on top of ownership. Ownership alone is not enough - measured 8 Sep 2026, three attempts, `Insufficient privileges`. |
| `SocradarBaseUrl` | `https://platform.socradar.com` | SOCRadar Platform base URL |

### Reusing an existing App Registration

If your tenant already has a consented SOCRadar App Registration, pass its client ID and
do not create a second one - a duplicate means asking your IT or security team for admin
consent again, and it leaves the tenant with two registrations that drift apart:

```bash
CreateAppRegistration=false
EntraIdClientId=<existing app id>
```

Then add the federated credential for the identity this deployment created. Whoever does
this needs to be an **owner of that App Registration** - that path is the one we measured.
Application Administrator and Cloud Application Administrator also cover it per the
Microsoft Graph documentation, though we did not test those. The person running the
deployment is not always one of them, so check before you start.

The exact command, with the identity's principal ID already filled in, is in the
deployment's `ficCommandToRun` output. If you would rather click than paste, the portal
path is: Microsoft Entra ID -> App registrations -> your app -> Certificates & secrets ->
Federated credentials -> Add credential -> scenario **Managed identity**, then pick the
`SOCRadar-EntraID-MI` identity from this deployment's resource group. Wizard labels move
around between tenants; if there is no managed-identity scenario, choose **Other issuer**
and type the three values instead - issuer `https://login.microsoftonline.com/<your tenant
id>/v2.0`, subject the `managedIdentityPrincipalId` output, audience
`api://AzureADTokenExchange`. The CLI command sends exactly those three.

Confirm it landed before you rely on the integration:

```bash
az ad app federated-credential list --id <existing app id> --query "[].name" -o tsv
```

## The workspace has to exist before you deploy

If you point the deployment at a workspace it does not create — `CreateWorkspace` at its default `false`,
or any `WorkspaceResourceGroup` — that workspace has to be there first. Set `CreateWorkspace=true` only for a greenfield install that should create its own. A wrong
`WorkspaceName` fails the deployment in its first step, `precheck-workspace-exists`,
and creates nothing. It used to create the storage account, the App Service Plan,
Application Insights, the identity and the Function App before failing, and leave them
standing.

Note that `WorkspaceResourceGroup` and `CreateWorkspace=true` together mean *use the
existing workspace in that resource group* — the template never creates a workspace
outside its own resource group. That combination now fails early and cleanly if the
workspace is not there.

## Existing installations

Deployments made before this template stopped stating workspace-level settings wrote a
pricing tier, retention and log-access mode on every deploy, and a template overwrites
every field it states. If the target workspace was on a **commitment tier**, that reset it
to `PerGB2018` (pay-as-you-go).

Check the current tier:

```bash
az monitor log-analytics workspace show -g <resource-group> -n <workspace> \
  --query "{sku:sku.name, lastSkuUpdate:sku.lastSkuUpdate}" -o json
```

If `lastSkuUpdate` lines up with when you deployed this integration and the tier isn't the
one you picked, reset your commitment tier from **Log Analytics workspaces > Usage and
estimated costs > Pricing tier**. The current template states no workspace-level settings at
all, so redeploying or upgrading an existing install — even with `CreateWorkspace=true` set
by mistake — cannot change its pricing tier, retention or daily cap.

## What Gets Deployed

| Resource | Purpose |
|----------|---------|
| Function App (Python 3.11) | Polls SOCRadar, performs Entra ID actions, writes to LAW |
| App Service Plan | Hosting plan for the Function App |
| User-Assigned Managed Identity | Secretless auth (Workload Identity Federation) |
| Storage Account | Function App runtime + checkpoint table |
| Application Insights | Function App telemetry |
| App Registration (Entra ID) | Microsoft Graph permissions (created automatically) |
| Federated Identity Credential | Binds the UAMI to the App Registration (no client secret) |
| Log Analytics workspace + Sentinel onboarding | Destination for findings |
| 3 scheduled analytics rules + 1 automation rule | Alert-backed incidents; enabled only with `IncidentMode=AlertBacked`, present but disabled otherwise |
| 4 custom LAW tables | `SOCRadar_Botnet_CL`, `SOCRadar_PII_CL`, `SOCRadar_VIP_CL`, `SOCRadar_EntraID_Audit_CL` |
| Data Collection Rule (DCR) | DCR-based Logs Ingestion API |
| 4 Sentinel workbooks | Dashboards for Botnet, PII, VIP, Combined |
| Role assignments | UAMI → Storage Table Data Contributor (checkpoint + ledger tables), UAMI → Website Contributor on the Function App (package staging), UAMI → Monitoring Metrics Publisher on the DCR (log ingestion). No Microsoft Sentinel role (see `EnableCreateIncident`) |
| LAW tables | Created with `retentionInDays: 30`, `Analytics` plan, whatever the workspace retention is. Change the table retention afterwards if you need more; a redeploy resets it to 30 |

## Microsoft Graph Permissions

The App Registration is created with all seven Graph Application permissions below, whichever actions you enable. Each is granted at deployment time (when `GrantAdminConsent=true`, Global Administrator or Privileged Role Administrator only) or after deployment via the portal click.

| Permission | Required For |
|------------|-------------|
| `User.Read.All` | `EnableUserLookup` |
| `User.RevokeSessions.All` | `EnableRevokeSession` |
| `GroupMember.ReadWrite.All` | `EnableAddToGroup`, `EnableRemoveFromGroup` |
| `User.EnableDisableAccount.All` | `EnableDisableAccount`, `EnableEnableAccount` |
| `User-PasswordProfile.ReadWrite.All` | `EnablePasswordChange` |
| `IdentityRiskyUser.ReadWrite.All` | `EnableConfirmRisky` |
| `UserAuthenticationMethod.ReadWrite.All` | `EnableForceMfaReregistration` |

If an action is disabled, its permission is still requested on the App Registration but is unused at runtime. To minimize the permission set, you can manually remove unused permissions from the App Registration after deployment.

## Incidents and the Microsoft Defender portal

Pick how a leaked credential becomes an incident with `IncidentMode`:

| Mode | What creates the incident | Visible in the Microsoft Defender portal | Needs a Microsoft Sentinel role for the Function App |
|------|---------------------------|------------------------------------------|------------------------------------------------------|
| `None` (default) | nothing | - | no |
| `AlertBacked` | three scheduled analytics rules, one per table, read the findings and raise an alert and an incident each | yes, like any analytics-rule incident (per Microsoft documentation; not measured on this product in the Defender portal) | no: the rules run in Microsoft Sentinel |
| `Direct` | the Function App, with a `PUT` to the Microsoft Sentinel incidents API | **no**: per [Microsoft documentation](https://learn.microsoft.com/en-us/azure/sentinel/microsoft-sentinel-defender-portal), incidents created through that API are not synchronized to the Defender portal | yes: **Microsoft Sentinel Responder** on the workspace for the identity, otherwise the call fails with 403 and is logged as `create_incident_failed` (retried on the next read; each retry counts against the per-run action ceiling) |

`AlertBacked` details:

- The rules are `SOCRadar Entra ID - Leaked credential (Botnet | PII exposure | VIP protection)`, **every hour**, looking back **7 days**. One alert, and one incident, per leaked account and alarm; an alert that already exists is not raised again **while it is inside that 7-day window**, so a re-read window or an incident closed by an analyst does not produce a second one. A finding the Function App writes again more than 7 days after its first alert raises a new alert and incident. The 7-day window is what the hourly frequency buys: Microsoft Sentinel refuses a query period of 2 days or more unless the rule runs at most hourly, and the rule engine does not read `SecurityAlert` further back than the query period.
- Expect the incident **up to about 75 minutes** after the Function App writes the finding: the rule runs once an hour, holds a row back 12 minutes so the previous run's alerts are visible to it, the platform runs a rule a few minutes behind the clock, and a new table can take up to 15 minutes for its first ingestion. Measured once: 57 minutes from the write to the incident.
- VIP findings are identified by `email`, else `keyword` (where the VIP API puts the address), else `vip_name`. A value that is not an address is shown as it is, with no `UPNSuffix`. In `AlertBacked` they raise incidents; they get no Entra ID lookup or action, and `Direct` raises no VIP incident.
- Every finding raises an alert, whatever the Microsoft Entra ID lookup said (`entra_status`). Filter on the `EntraStatus` custom detail in an automation rule if you only want matches.
- The alert carries the account (`Name` + `UPNSuffix`) and, for botnet findings, the device address as entities, and the custom details `AlarmId`, `Source`, `EntraStatus`, `ActionsTaken`, `SocradarSeverity`, `DedupKey`. Severity follows the finding (`CRITICAL` and `HIGH` become High). The leaked credential itself is never selected by a rule.
- An automation rule adds the labels `SOCRadar` and `LeakedCredential`. `Direct` puts three labels on its incidents (`SOCRadar`, the source in capitals such as `BOTNET`, and `LeakedCredential`); in `AlertBacked` the source is in the title and in the `Source` custom detail instead.
- The rules are deployed in every mode and enabled only in `AlertBacked`: redeploying with another mode turns them off, redeploying with `AlertBacked` keeps them on. In `None` and `Direct` they are present but disabled.
- A first run that imports a large backlog raises one incident per finding. A rule raises at most 149 alerts per run; the rest follow on the next runs.

## Sentinel Workbooks

Four workbooks are deployed automatically:

- **Botnet Protection Dashboard** — credentials harvested by botnets
- **PII Protection Dashboard** — credentials exposed in data breaches
- **VIP Protection Dashboard** — VIP user exposures
- **Combined Dashboard** — single pane covering all three sources, with tenant-level breakdown

Open them in **Microsoft Sentinel** → **Workbooks** → tab "My Workbooks". In the Microsoft Defender portal they are under **Microsoft Sentinel** > **Threat management** > **Workbooks**. The Workbooks page in the Defender portal shows data from the primary workspace only; if this workspace is secondary, query the tables with Advanced hunting instead. Microsoft Sentinel in the Azure portal is supported until 31 March 2027; after that it is available only in the Microsoft Defender portal.

## Verification

After deployment, query the audit table to confirm the Function App is running:

```kql
SOCRadar_EntraID_Audit_CL
| where TimeGenerated > ago(2h)
| project TimeGenerated, source, total_records, found_count, not_found_count,
          domain_filtered, no_address_count, lookup_disabled_count,
          no_token_count, lookup_failed_count, error_count,
          truncated, capped, duration_sec
| order by TimeGenerated desc
```

Every record a **finished** run handled falls into exactly one of those
buckets, and together with `error_count` they add up to `total_records`.
A run that reports `truncated` legitimately accounts for less — the tail is
read again next run. If the parts do not close on a finished run, the summary
is hiding something:

```kql
SOCRadar_EntraID_Audit_CL
| where TimeGenerated > ago(7d) and not(truncated) and isnotempty(total_records)
| extend accounted = found_count + not_found_count + domain_filtered
                   + no_address_count + lookup_disabled_count + no_token_count
                   + lookup_failed_count + error_count
| where accounted != total_records
| project TimeGenerated, source, total_records, accounted
```

Anything that went wrong recently — each of these also means the window was
held and will be read again (`import_window_abandoned` in the same table says
a window was given up after too many holds):

```kql
SOCRadar_EntraID_Audit_CL
| where TimeGenerated > ago(1d)
        and (error_count > 0 or truncated or capped or lookup_failed_count > 0)
| project TimeGenerated, source, error_count, lookup_failed_count, truncated, capped
```

For matched users and the actions taken (`*_skipped_duplicate` means a re-read
window found the action already applied; `skipped_capped` means the per-run
action ceiling was reached and the account waits for a re-read of the same window, which is
given up after 5 held runs; accounts not reached by then get no action;
SOCRadar alarms are closed with what the accounts leave of the ceiling, the rest on the re-read;
`force_mfa_rereg_partial_failed` means only some MFA methods were deleted — finish
the reset by hand). One SOCRadar alarm can carry many findings and is left open if any
of them failed, was capped or could not be checked:

```kql
union SOCRadar_Botnet_CL, SOCRadar_PII_CL, SOCRadar_VIP_CL
| where TimeGenerated > ago(2h)
| where entra_status == "found"
| project TimeGenerated, source, email, actions_taken, entra_tenant_id
| order by TimeGenerated desc
```

With `EnableResolveAlarm=true`: if one window needs more than 250 actions and alarm closes (5 runs of 50), alarms still waiting when it is given up stay open and are not retried; with 250 or more actions on accounts alone, none is closed. Close them in SOCRadar.

## Notes

- **Password handling**: Passwords are sanitized immediately on fetch. By default only `password_present` (bool) and `password_masked` are written to Log Analytics. Set `EnableLogPlaintextPassword=true` only if you have a compelling reason (not recommended).
- **Checkpoint**: Each source stores its last processed date (`YYYY-MM-DD`) in Azure Table Storage. A run that did not finish cleanly (errors, failed lookups, time budget, action ceiling) keeps the checkpoint and reads the same window again, so the same record can be written to the LAW tables more than once (`summarize arg_max(TimeGenerated, *) by email, log_date` in KQL gives the latest). Remediation actions are not repeated: an idempotency ledger records each applied action per person and window.
- **Lookup**: users are looked up by UPN only (`users/{address}`); an address that is only an alias is reported as `not_found`. Values that are not a plain address (no `@`, more than one `@`, or containing `/ ? # \ %` or whitespace) are not sent to Graph and land as `skipped_no_address`. Username-style botnet records are in this group; they were `not_found` before.
- **Workspace soft-delete**: If you delete and recreate a workspace with the same name within 14 days, old data reappears. Use a different name or wait 14 days.
- **Network requirements**: Outbound HTTPS access from the Function App to `platform.socradar.com` and `graph.microsoft.com`. If your network uses a proxy or firewall, whitelist these domains.
- **A failed `Failure-Anomalies-Alert-Rule-Deployment` is Azure's, not ours**: after a
  successful install the resource group's deployment history may show one. Azure creates
  that smart detection rule by itself when Application Insights appears, and it fails with
  `MissingSubscriptionRegistration` on a subscription that has not registered the
  `Microsoft.AlertsManagement` provider (measured 7 Sep 2026, present even in a healthy
  production resource group). Nothing in this template refers to it and the integration
  works without it. Register that provider if you want the alert:
  `az provider register --namespace Microsoft.AlertsManagement`.

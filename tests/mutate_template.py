#!/usr/bin/env python3
"""Break the template on purpose and prove the gate notices.

This repository is bicep-sourced: azuredeploy.json is a build product. Mutating
the JSON would prove nothing about what the next `az bicep build` produces, so
each mutation edits azuredeploy.bicep, RECOMPILES, runs the test that should
catch it, and restores both files.

A mutation that survives is BLIND. A mutation whose anchor no longer matches is
a FAILURE, not a skip: a stale anchor is how a mutation set quietly stops
testing anything.

    python3 tests/mutate_template.py
"""

import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BICEP = os.path.join(REPO, "production", "azuredeploy.bicep")
JSON = os.path.join(REPO, "production", "azuredeploy.json")
MODULE = os.path.join(REPO, "production", "nested_workspace_precheck.bicep")
TABLES = os.path.join(REPO, "production", "nested_law_tables.bicep")
RULES = os.path.join(REPO, "production", "nested_alert_rules.bicep")
RELEASE = os.path.join(REPO, ".github", "workflows", "release.yml")

GATE = "test_workspace_guard_unit.py"
COUPLING = "test_template_coupling_unit.py"
ISSUER = "test_lookup_and_actions_unit.py"
KEYCHECK = "test_key_check_unit.py"
MESSAGES = "test_script_messages_unit.py"
WSDEFAULT = "test_create_workspace_default_unit.py"
INCIDENTS = "test_alert_backed_unit.py"

# (label, file, find, replace, test pattern)
MUTATIONS = [
    ("package URL failure back on stdout", BICEP,
     'echo "package URL returned HTTP $code" >&2; exit 1',
     'echo "package URL returned HTTP $code"; exit 1',
     MESSAGES),
    ("index timeout failure back on stdout", BICEP,
     "no function was indexed in 10 minutes\\' >&2; exit 1",
     "no function was indexed in 10 minutes\\'; exit 1",
     MESSAGES),
    ("401 message back on stdout", BICEP,
     "check SocradarApiKey and deploy again\\' >&2; exit 1 ;;",
     "check SocradarApiKey and deploy again\\'; exit 1 ;;",
     KEYCHECK),
    ("a 401 no longer stops the deploy", BICEP,
     "and deploy again\\' >&2; exit 1 ;;",
     "and deploy again\\' >&2 ;;",
     KEYCHECK),
    ("key on curl's command line", BICEP,
     '-K - "$BASE_URL',
     '-H "API-Key: $SOCRADAR_API_KEY" "$BASE_URL',
     KEYCHECK),
    ("key is a plain environment value", BICEP,
     "secureValue: SocradarApiKey",
     "value: SocradarApiKey",
     KEYCHECK),
    ("key check after the package download", BICEP,
     "set -e\\n# key check",
     'set -e\\ncode=$(curl -s -o /dev/null -L "$PACKAGE_URL")\\n# key check',
     KEYCHECK),
    ("CreateWorkspace defaults to true again", BICEP,
     "param CreateWorkspace bool = false",
     "param CreateWorkspace bool = true",
     WSDEFAULT),
    ("guard removed entirely", BICEP,
     "module precheck_workspace_exists './nested_workspace_precheck.bicep' = if (!workspaceIsCreatedHere) {",
     "module precheck_workspace_exists './nested_workspace_precheck.bicep' = if (false) {",
     GATE),
    ("guard evaluated in the parent scope", MODULE,
     "output customerId string = ws.properties.customerId",
     "output customerId string = ws.id",
     GATE),
    ("guard stops reading the workspace", MODULE,
     "output customerId string = ws.properties.customerId",
     "output nothing string = 'ok'",
     GATE),
    ("guard always looks in the deployment resource group", BICEP,
     "  scope: resourceGroup(empty(WorkspaceResourceGroup) ? resourceGroup().name : WorkspaceResourceGroup)\n  params: {\n    WorkspaceName: WorkspaceName\n  }\n}\n",
     "  scope: resourceGroup(resourceGroup().name)\n  params: {\n    WorkspaceName: WorkspaceName\n  }\n}\n",
     GATE),
    ("condition written out a second time", BICEP,
     "resource Workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = if (workspaceIsCreatedHere) {",
     "resource Workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = if (CreateWorkspace && empty(WorkspaceResourceGroup)) {",
     GATE),
    ("one resource stops waiting for the guard", BICEP,
     "  dependsOn: [\n    precheck_workspace_exists\n    storageAccountName_default_table\n  ]",
     "  dependsOn: [\n    storageAccountName_default_table\n  ]",
     GATE),
    ("tables back in the deployment's own resource group", BICEP,
     "module lawTables './nested_law_tables.bicep' = {\n  name: 'socradar-law-tables'\n  scope: resourceGroup(empty(WorkspaceResourceGroup) ? resourceGroup().name : WorkspaceResourceGroup)",
     "module lawTables './nested_law_tables.bicep' = {\n  name: 'socradar-law-tables'\n  scope: resourceGroup(resourceGroup().name)",
     GATE),
    ("a table column disappears", TABLES,
     "          name: 'TimeGenerated'\n          type: 'dateTime'",
     "          name: 'TimeGenerated_x'\n          type: 'dateTime'",
     COUPLING),
    ("FIC script issuer follows EntraIdTenantId", BICEP,
     "{ name: 'TENANT_ID', value: subscription().tenantId }",
     "{ name: 'TENANT_ID', value: empty(EntraIdTenantId) ? subscription().tenantId : EntraIdTenantId }",
     ISSUER),
    ("printed FIC command issuer follows EntraIdTenantId", BICEP,
     '"issuer":"https://login.microsoftonline.com/${subscription().tenantId}/v2.0"',
     '"issuer":"https://login.microsoftonline.com/${(empty(EntraIdTenantId)?subscription().tenantId:EntraIdTenantId)}/v2.0"',
     ISSUER),
    ("release gate: refusal no longer fails the job", RELEASE,
     "            exit 1\n", "            exit 0\n", ISSUER),
    ("release gate: comparison inverted", RELEASE,
     '[ "$GITHUB_SHA" != "$TIP" ]', '[ "$GITHUB_SHA" = "$TIP" ]', ISSUER),
    ("release gate: compares against HEAD (always the tag in CI)", RELEASE,
     "TIP=$(git rev-parse origin/master)", "TIP=$(git rev-parse HEAD)", ISSUER),
    ("one rule stays on whatever the mode is", RULES,
     "    enabled: Enabled\n", "    enabled: true\n", INCIDENTS),
    ("rules enabled for Direct instead of AlertBacked", BICEP,
     "Enabled: effectiveIncidentMode == 'AlertBacked'",
     "Enabled: effectiveIncidentMode == 'Direct'",
     INCIDENTS),
    ("rules only exist in AlertBacked, so a mode switch leaves them on", BICEP,
     "module alertRules './nested_alert_rules.bicep' = {",
     "module alertRules './nested_alert_rules.bicep' = if (effectiveIncidentMode == 'AlertBacked') {",
     INCIDENTS),
    ("AlertBacked still lets the function create incidents", BICEP,
     "value: string(effectiveIncidentMode == 'Direct')",
     "value: string(EnableCreateIncident || effectiveIncidentMode != 'None')",
     INCIDENTS),
    ("the legacy flag no longer means Direct", BICEP,
     "(IncidentMode == 'None' && EnableCreateIncident) ? 'Direct' : IncidentMode",
     "IncidentMode",
     INCIDENTS),
    ("a credential column reaches the alert", RULES,
     "| project TimeGenerated, email, source, alarm_id, severity, entra_status, actions_taken, device_ip",
     "| project TimeGenerated, email, source, alarm_id, severity, entra_status, actions_taken, device_ip, password_masked",
     INCIDENTS),
    ("the dedup join looks at the wrong key", RULES,
     "join kind=leftanti Alerted on $left.DedupKey == $right.AlertedKey",
     "join kind=leftanti Alerted on $left.AlarmIdText == $right.AlertedKey", INCIDENTS),
    ("the query period shrinks back to one day", RULES,
     "queryPeriod: 'P7D'", "queryPeriod: 'P1D'", INCIDENTS),
    ("the rule runs every 10 minutes again, which Sentinel refuses with a 7-day period", RULES,
     "queryFrequency: 'PT1H'", "queryFrequency: 'PT10M'", INCIDENTS),
    ("the rows are read over one day while the alerts are remembered for seven", RULES,
     "ingestion_time() > ago(7d)", "ingestion_time() > ago(1d)", INCIDENTS),
    ("a VIP address in keyword is ignored", RULES,
     "coalesce(email, keyword, vip_name)", "coalesce(email, vip_name)", INCIDENTS),
    ("a VIP row that only has a name loses it", RULES,
     "coalesce(email, keyword, vip_name)", "coalesce(email, keyword)", INCIDENTS),
    ("the VIP dedup key changes shape, so old alerts are raised again", RULES,
     'strcat(source, "|", tostring(alarm_id), "|", tolower(VipId))',
     'strcat(source, "|", tolower(VipId), "|", tostring(alarm_id))', INCIDENTS),
]


def compile_template():
    r = subprocess.run(["az", "bicep", "build", "--file", BICEP, "--outfile", JSON],
                       capture_output=True, text=True, timeout=300)
    # A mutation that does not compile is caught too: the gate cannot run, which
    # is a louder failure than a red test.
    return r.returncode == 0, (r.stderr or "")[-400:]


def run_gate(pattern):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "unittest", "discover",
                        "-s", "tests/unit", "-p", pattern],
                       cwd=REPO, capture_output=True, text=True, timeout=180, env=env)
    return r.returncode == 0


def main():
    backups = {p: p + ".mutbak" for p in (BICEP, JSON, MODULE, TABLES, RULES, RELEASE)}
    for src, dst in backups.items():
        shutil.copy2(src, dst)

    ok, err = compile_template()
    if not ok:
        print("REFUSING: the template does not compile before any mutation\n" + err)
        return 2
    if not run_gate(GATE):
        print("REFUSING: the gate is already red, so nothing it says about a "
              "mutation means anything (EXP-AZURE-0148)")
        return 2

    blind, broken = [], []
    try:
        for label, path, find, repl, pattern in MUTATIONS:
            text = open(path, encoding="utf-8").read()
            if find not in text:
                broken.append(label)
                print("ANCHOR GONE  %s" % label)
                continue
            open(path, "w", encoding="utf-8").write(text.replace(find, repl, 1))
            compiled, cerr = (True, "") if path == RELEASE else compile_template()
            if not compiled:
                print("caught (build) %s" % label)
            elif run_gate(pattern):
                blind.append(label)
                print("BLIND        %s" % label)
            else:
                print("caught       %s" % label)
            for src, dst in backups.items():
                shutil.copy2(dst, src)
    finally:
        for src, dst in backups.items():
            shutil.copy2(dst, src)
            os.remove(dst)

    ok, _ = compile_template()
    print("\n%d mutations, %d blind, %d stale anchors" %
          (len(MUTATIONS), len(blind), len(broken)))
    if blind or broken or not ok:
        return 1
    print("every mutation was caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())

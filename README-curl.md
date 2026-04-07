# AP Radio Report — curl Walkthrough

## What Is Cisco Catalyst Center?

Cisco Catalyst Center (formerly DNA Center) is a network management and automation platform for Cisco enterprise networks. It manages switches, routers, and wireless access points (APs) from a central dashboard and exposes its capabilities through a REST API.

This walkthrough uses that REST API directly — no Python, no SDK, just `curl` commands.

## What Is a Flexible Report?

Catalyst Center includes a built-in reporting engine called **Flexible Reports**. You interact with it through a multi-step API workflow:

1. **Discover** the report type you want (called a "view").
2. **Create** a report definition — a configuration object that says what data you want, over what time range, and with which output format.
3. **Wait** for Catalyst Center to execute the report in the background.
4. **Download** the result as JSON, CSV, or PDF.

The AP Radio Report returns per-radio metrics for every wireless access point managed by the cluster — things like channel, TX power, client count, and radio utilisation.

> **If your Catalyst Center cluster has no APs managed in inventory, the downloaded result will have an empty `apDetailByRadio` array. This is correct behaviour — the script and API are working. Add APs to your inventory to see actual data.**

## What Does This Walkthrough Cover?

This document covers the same nine-step workflow as the Python script, expressed entirely as `curl` commands. Use this as a reference when testing the API directly, debugging individual steps, or integrating the endpoints into another tool.

---

## Prerequisites

- `curl` installed and available in your shell.
- `jq` installed for readable JSON output and value extraction. Install on macOS with `brew install jq`.
- Network access to your Catalyst Center instance.
- A Catalyst Center account with sufficient privileges to create and execute reports.

---

## Set Up Shell Variables

Define these variables once at the start of your session. Every command below references them so you only need to update this block if your environment changes.

```bash
CC_HOST="https://dnac.example.com"
CC_USER="admin"
CC_PASS='your-password'   # Use single quotes if password contains special characters (e.g. !)
```

> **TLS note:** All `curl` commands below include `-k` (skip certificate verification). This is required for most enterprise Catalyst Center deployments which use self-signed certificates. If your instance has a trusted CA certificate installed, remove the `k` from `-sk` in each command.

---

## Step 1 — Authenticate

Catalyst Center uses token-based authentication. Send your credentials once to obtain a token, then include it in every subsequent request as the `X-Auth-Token` header.

**Endpoint:** `POST /dna/system/api/v1/auth/token`

```bash
TOKEN=$(curl -sk -X POST \
  "${CC_HOST}/dna/system/api/v1/auth/token" \
  -u "${CC_USER}:${CC_PASS}" \
  -H "Content-Type: application/json" \
  | jq -r '.Token')

echo "Token: ${TOKEN}"
```

> The response body is `{"Token": "..."}`. The `jq -r '.Token'` expression extracts the token string and stores it in the `TOKEN` variable for the remaining steps.

---

## Step 2 — List View Groups

Retrieve all available flexible report view groups. The output shows every reporting category available in your Catalyst Center instance. Find the entry whose `viewGroupName` or `name` corresponds to AP Radio or the Wireless Access Point category.

**Endpoint:** `GET /dna/intent/api/v1/data/view-groups`

```bash
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq .
```

The response is an array of report category objects. Here is the real output from a Catalyst Center 2.3.7.9 instance (truncated to the relevant entry):

```json
[
  { "viewGroupId": "357ae6a4-05b0-42c4-8607-7817d35366f2", "name": "SWIM",                 "category": "SWIM" },
  { "viewGroupId": "b3760891-1e1f-465a-a018-bbd428c17018", "name": "Security Advisories",  "category": "Security Advisories" },
  { "viewGroupId": "d7afe5c9-4941-4251-8bf5-0fb643e90888", "name": "Executive Summary",    "category": "Executive" },
  { "viewGroupId": "c8bfe5c9-4941-4251-8bf5-0fb643e90816", "name": "Access Point",         "category": "AP" },
  { "viewGroupId": "d1f59396-bfd7-4de6-829f-0b3abcc7bd17", "name": "Inventory",            "category": "Inventory" },
  { "viewGroupId": "d7afe5c9-4941-4251-8bf5-0fb643e90847", "name": "Client",               "category": "Client" }
]
```

The entry you want is **`"name": "Access Point"` / `"category": "AP"`**. Set its `viewGroupId`:

```bash
VIEW_GROUP_ID="c8bfe5c9-4941-4251-8bf5-0fb643e90816"
```

Or extract it automatically with `jq`:

```bash
VIEW_GROUP_ID=$(curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq -r '.[] | select(.category == "AP") | .viewGroupId')
echo "View Group ID: ${VIEW_GROUP_ID}"
```

---

## Step 3 — Discover the AP Radio View

Fetch the details for the view group you identified in step 2. The response lists all individual views (reports) inside that group. Identify the entry with a `viewName` or `name` that matches `AP Radio`.

**Endpoint:** `GET /dna/intent/api/v1/data/view-groups/{viewGroupId}`

```bash
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups/${VIEW_GROUP_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq .
```

The response lists all views inside the Access Point group. Here is the real output from a Catalyst Center 2.3.7.9 instance:

```json
{
  "viewGroupId": "c8bfe5c9-4941-4251-8bf5-0fb643e90816",
  "views": [
    { "viewId": "05cfaed0-e1f8-4ee4-a596-fcaad23dda05", "viewName": "AP",                            "description": "Detailed list of Access Points in the network" },
    { "viewId": "b1ff1270-e27c-416e-bccc-b929fbd8fe3b", "viewName": "AP Radio",                     "description": "Detailed list of Access Point Radios in the network" },
    { "viewId": "79c9c720-afc0-4753-9a22-ce8734959f76", "viewName": "AP - Usage and Client Breakdown","description": "Breakdown of clients and usage by OS types, SSID and VLAN" },
    { "viewId": "a12d49a7-b523-460b-bc97-981072715b8d", "viewName": "Worst Interferers",             "description": "Interferers detected by AP Radio sorted by severity" },
    { "viewId": "7a5476da-9ba6-11ec-b909-0242ac120002", "viewName": "AP RRM Events",                 "description": "AP RRM Events over time grouped by APs" }
  ]
}
```

The entry you want is **`"viewName": "AP Radio"`**. Set its `viewId`:

```bash
VIEW_ID="b1ff1270-e27c-416e-bccc-b929fbd8fe3b"
```

Or extract it automatically with `jq`:

```bash
VIEW_ID=$(curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups/${VIEW_GROUP_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq -r '.views[] | select(.viewName == "AP Radio") | .viewId')
echo "View ID: ${VIEW_ID}"
```

---

## Step 4 — Retrieve Full View Details

Fetch the complete metadata for the AP Radio view. This response is the source of truth for building the report payload in step 5. It contains:

- `formats` — the output formats the view supports (JSON, CSV, PDF).
- `fieldGroups` — column groups and field names available for this report.
- `filters` — filter definitions including which ones are required and their allowed value shapes.

> **`viewGroupVersion` is NOT returned by this endpoint** on Catalyst Center 2.3.7.9. You must hardcode it as `"2.0.0"` in the report payload. Similarly, `dataCategory` is not returned here — use `"AP"` from the view group list (step 2).

**Endpoint:** `GET /dna/intent/api/v1/data/view-groups/{viewGroupId}/views/{viewId}`

```bash
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups/${VIEW_GROUP_ID}/views/${VIEW_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq .
```

Here is the real response from a Catalyst Center 2.3.7.9 instance (field-level details condensed for readability):

```json
{
  "viewId": "b1ff1270-e27c-416e-bccc-b929fbd8fe3b",
  "viewName": "AP Radio",
  "formats": [
    { "name": "CSV",  "format": "CSV",  "default": true  },
    { "name": "JSON", "format": "JSON", "default": false },
    { "name": "Tableau Data Extract", "format": "TDE", "default": false }
  ],
  "fieldGroups": [
    {
      "fieldGroupName": "apDetailByRadio",
      "fieldGroupDisplayName": "AP Detail by AP Radio",
      "tableId": "3ab70b14-d258-11e8-a8d5-f2801f1b9345",
      "fields": [
        { "name": "name",                  "displayName": "AP Name" },
        { "name": "slot",                  "displayName": "Radio" },
        { "name": "frequency",             "displayName": "Frequency (GHz)" },
        { "name": "channels",              "displayName": "Channels" },
        { "name": "txPower",               "displayName": "Tx Power (dBm)" },
        { "name": "radioUtil_max",         "displayName": "Max Radio Utilization (%)" },
        { "name": "radioClientCount_max",  "displayName": "Max Client Count" },
        { "name": "radioClientCount_avg",  "displayName": "Average Client Count" },
        { "name": "txBytes_sum",           "displayName": "Tx (MB)" },
        { "name": "rxBytes_sum",           "displayName": "Rx (MB)" },
        { "name": "wlcName",               "displayName": "WLC Name" },
        { "name": "siteHierarchy",         "displayName": "Site" }
      ]
    }
  ],
  "filters": [
    { "name": "TimeRange", "displayName": "Time Range",             "type": "TIME_RANGE",          "required": false },
    { "name": "Location",  "displayName": "Location",               "type": "MULTI_SELECT_TREE",   "required": false },
    { "name": "Wlc",       "displayName": "Wireless Controller",    "type": "MULTI_SELECT",        "required": false },
    { "name": "SortBy",    "displayName": "Sort By (Descending)",   "type": "SINGLE_SELECT_ARRAY", "required": true  },
    { "name": "Limit",     "displayName": "Limit",                  "type": "SINGLE_SELECT_ARRAY", "required": true  }
  ]
}
```

**Key observations from this response:**

| Field | What it tells you |
| --- | --- |
| `formats[].format == "JSON"` | JSON output is supported — use `"formatType": "JSON"` in step 5 |
| `fieldGroups[0].fieldGroupName` | `"apDetailByRadio"` — this is the key in the downloaded report that holds the data rows |
| `filters` — `SortBy`, `Limit` | `"required": true` — these must have values or the API returns HTTP 412 |
| `filters` — `TimeRange`, `Location`, `Wlc` | `"required": false` — still must be included in the payload, but can use empty/default values |
| `SortBy` allowed values | `name`, `radioUtil_max`, `txUtilPct_max`, `rxUtilPct_max`, `radioClientCount_max` |
| `Limit` allowed values | `10`, `25`, `50`, `999999999` (use `999999999` to return all APs) |

Set the variables needed for step 5:

```bash
VIEW_GROUP_VERSION="2.0.0"   # Not returned by API on 2.3.7.9 — hardcode this value
VIEW_NAME="AP Radio"
DATA_CATEGORY="AP"            # From the view group list in step 2 (category field)
```

---

## Step 5 — Build the Report Payload

There is no API call in this step. Construct the JSON body for step 6 from the values collected in the previous steps.

Key decisions baked into this payload:

- `"schedule": {"type": "SCHEDULE_NOW"}` tells Catalyst Center to **auto-execute the report immediately on creation**. No separate execute call is needed. The `executionId` appears in `GET /executions` within seconds of creation.
- `"deliveries": [{"type": "DOWNLOAD"}]` is the required default delivery type. The array must have exactly one entry.
- `"format": {"formatType": "JSON", "name": "JSON"}` requests JSON output.
- `"fieldGroups": []` — send an empty array. Catalyst Center automatically selects all available fields. Sending the extracted `fieldGroups` from step 4 (which contains an internal `tableId`) causes a proxy-level 500 error on this instance.
- `"filters"` must include **all** filters defined by the view. Required filters need valid values; optional MULTI_SELECT and MULTI_SELECT_TREE filters take an empty array; TIME_RANGE and SINGLE_SELECT_ARRAY filters need the specific value shapes shown below.

> **SINGLE_SELECT_ARRAY values** must be an array of `{"value": ..., "displayValue": ...}` objects, not a plain string.
> For example: `"value": [{"value": "name", "displayValue": "AP Name"}]`

```bash
REPORT_NAME="AP Radio Report $(date '+%Y-%m-%d %H:%M:%S')"

REPORT_PAYLOAD=$(jq -n \
  --arg cat "${DATA_CATEGORY}" \
  --arg name "${REPORT_NAME}" \
  --arg gid "${VIEW_GROUP_ID}" \
  --arg gver "${VIEW_GROUP_VERSION}" \
  --arg vname "${VIEW_NAME}" \
  --arg vid "${VIEW_ID}" \
  --arg tz "America/Toronto" \
  '{
    dataCategory: $cat,
    name: $name,
    viewGroupId: $gid,
    viewGroupVersion: $gver,
    schedule: { type: "SCHEDULE_NOW", timeZoneId: $tz },
    deliveries: [{ type: "DOWNLOAD" }],
    tags: [],
    view: {
      name: $vname,
      viewId: $vid,
      format: { formatType: "JSON", name: "JSON" },
      fieldGroups: [],   # empty = DNAC auto-selects all fields
      filters: [
        {
          name: "TimeRange", displayName: "Time Range", type: "TIME_RANGE",
          value: { timeRangeOption: "LAST_7_DAYS", startDateTime: 0, endDateTime: 0, timeZoneId: $tz }
        },
        {
          name: "Location", displayName: "Location", type: "MULTI_SELECT_TREE",
          value: []
        },
        {
          name: "Wlc", displayName: "Wireless Controller", type: "MULTI_SELECT",
          value: []
        },
        {
          name: "SortBy", displayName: "Sort By (Descending)", type: "SINGLE_SELECT_ARRAY",
          value: [{ value: "name", displayValue: "AP Name" }]
        },
        {
          name: "Limit", displayName: "Limit", type: "SINGLE_SELECT_ARRAY",
          value: [{ value: "999999999", displayValue: "ALL" }]
        }
      ]
    }
  }')

echo "${REPORT_PAYLOAD}" | jq .
```

> The `fieldGroups` array is left empty in this example for brevity. In practice you must paste the `fieldGroups` array from the step 4 response into the payload, or use the `jq --argjson` flag to inject it programmatically as shown in the one-shot script below.
>
> If your AP Radio view uses additional required filters, add entries with the correct type and value shape. The filter names, types, and allowed values all come from the step 4 `filters` array.

---

## Step 6 — Create the Report Definition

Submit the payload to create the report in Catalyst Center. The response includes a `reportId` that you carry into every step from here onward.

**Endpoint:** `POST /dna/intent/api/v1/data/reports`

```bash
CREATE_RESPONSE=$(curl -sk -X POST \
  "${CC_HOST}/dna/intent/api/v1/data/reports" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json" \
  -d "${REPORT_PAYLOAD}")

REPORT_ID=$(echo "${CREATE_RESPONSE}" | jq -r '.reportId // .response.reportId')
echo "Report ID: ${REPORT_ID}"
```

Expected output:

```
Report ID: 9d4dca0a-723b-4fea-8f44-3c5c6db4ef51
```

> **`SCHEDULE_NOW` auto-executes on creation.** The create response returns `"executions": []` and `"reportWasExecuted": false` at the moment of creation, but the execution is already queued. Within a few seconds, `GET /executions` will return an entry with an `executionId` and `"reportWasExecuted": true`. **Do not POST to the execute endpoint** — it returns 404 because the report was already executed.
>
> Verify anytime with:
> ```bash
> curl -sk -X GET "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions" \
>   -H "X-Auth-Token: ${TOKEN}" -H "Accept: application/json" | jq '{reportId,reportWasExecuted,executions}'
> ```

---

## Step 7 — Get the Execution ID

`SCHEDULE_NOW` auto-executes the report on creation. **Do not POST to the execute endpoint** — it will return 404 because the job is already running. Instead, poll `GET /executions` until the `executionId` appears (usually within 1–5 seconds).

**Endpoint:** `GET /dna/intent/api/v1/data/reports/{reportId}/executions`

```bash
# Poll until executionId appears (runs up to 10 times, 3s apart)
for i in $(seq 1 10); do
  EXECUTION_ID=$(curl -sk -X GET \
    "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions" \
    -H "X-Auth-Token: ${TOKEN}" \
    -H "Accept: application/json" \
    | jq -r '.executions[0].executionId // empty')
  if [[ -n "${EXECUTION_ID}" ]]; then
    echo "Execution ID: ${EXECUTION_ID}"
    break
  fi
  echo "Waiting... (attempt ${i})"
  sleep 3
done
```

Expected output:
```
Execution ID: 63abd8eb-5eae-461e-bd22-13f88265023c
```

---

## Step 8 — Poll Execution Status

Check execution status repeatedly until `processStatus` or `requestStatus` is `SUCCESS` or `COMPLETED`. Run the command below and repeat it every 10–15 seconds until you see a terminal status.

**Primary endpoint:** `GET /dna/intent/api/v1/data/reports/{reportId}/executions/{executionId}`

```bash
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions/${EXECUTION_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq '{processStatus: .processStatus, requestStatus: .requestStatus, errors: .errors}'
```

If the above endpoint returns a 404 or does not include the execution you are looking for, use the fallback to list all executions for the report:

**Fallback endpoint:** `GET /dna/data/api/v1/flexible-report/report/{reportId}/executions`

```bash
curl -sk -X GET \
  "${CC_HOST}/dna/data/api/v1/flexible-report/report/${REPORT_ID}/executions" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json" \
  | jq .
```

Poll until you see one of these terminal states:

| `processStatus` / `requestStatus` | Meaning |
| --- | --- |
| `SUCCESS` or `COMPLETED` | Report is ready to download |
| `FAILURE`, `FAILED`, or `ERROR` | Execution failed; inspect the `errors` field |

---

## Step 9 — Download the Report Content

Once execution status is `SUCCESS` or `COMPLETED`, fetch the report content.

**Endpoint:** `GET /dna/intent/api/v1/data/reports/{reportId}/executions/{executionId}`

> **Important — `Accept: application/octet-stream`:** The Catalyst Center download endpoint may return HTTP 406 if you send `Accept: application/json`. Use `application/octet-stream` instead. The response body is still valid JSON text; the `Accept` header just tells the server you will accept a binary/stream response.

Print to terminal:

```bash
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions/${EXECUTION_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/octet-stream" \
  | jq .
```

Save directly to a file:

```bash
mkdir -p outputs
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions/${EXECUTION_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/octet-stream" \
  | jq . > outputs/ap-radio-report.json

echo "Saved to outputs/ap-radio-report.json"
```

### Understanding the Output

The response is a JSON object with this shape:

```json
{
  "filters": [
    { "name": "TimeRange", "value": "..." },
    { "name": "SortBy",    "value": "..." }
  ],
  "apDetailByRadio": [
    {
      "apName":      "AP-Floor2-West",
      "macAddress":  "00:1a:2b:3c:4d:5e",
      "band":        "5 GHz",
      "channel":     "36",
      "txPower":     "17 dBm",
      "clientCount": 12
    }
  ]
}
```

The `filters` array summarises the parameters used to generate the report. The `apDetailByRadio` array contains one entry per radio per AP.

> **Empty `apDetailByRadio`?** If the array is empty — `"apDetailByRadio": []` — it means your Catalyst Center cluster has no APs in its managed inventory. This is **not an error**. The API call succeeded. Add access points to the Catalyst Center inventory and re-run the report to get data.

---

## Complete One-Shot Script

The block below chains all nine steps into a single shell script for convenience. Adjust the variables at the top for your environment, paste it into your terminal, and review the output at each stage.

```bash
#!/usr/bin/env bash
set -euo pipefail

# --- Configuration ---
CC_HOST="https://dnac.example.com"
CC_USER="admin"
CC_PASS="your-password"
OUTPUT_FILE="outputs/ap-radio-report.json"
POLL_INTERVAL=10
TIMEOUT=900
# -k is included in all curl commands for self-signed certificate compatibility.
# Remove the k from -sk if your instance has a trusted CA certificate.

# --- Step 1: Authenticate ---
echo "[1/9] Authenticating..."
TOKEN=$(curl -sk -X POST \
  "${CC_HOST}/dna/system/api/v1/auth/token" \
  -u "${CC_USER}:${CC_PASS}" \
  -H "Content-Type: application/json" \
  | jq -r '.Token')
echo "      Token acquired."

# --- Step 2: List view groups ---
echo "[2/9] Listing view groups..."
VIEW_GROUPS=$(curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json")
echo "${VIEW_GROUPS}" | jq '[.[] | {name, viewGroupId}]'

# --- Step 3: Find AP Radio view group ---
echo "[3/9] Searching for AP Radio view group..."
VIEW_GROUP_ID=$(echo "${VIEW_GROUPS}" \
  | jq -r '[.[] | select((.viewGroupName // .name) | test("AP|Access Point|Wireless"; "i"))] | first | .viewGroupId // .id')
echo "      View group ID: ${VIEW_GROUP_ID}"

GROUP_DETAILS=$(curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups/${VIEW_GROUP_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json")

VIEW_ID=$(echo "${GROUP_DETAILS}" \
  | jq -r '[.. | objects | select((.viewName // .name) | strings | test("AP Radio"; "i"))] | first | .viewId // .id')
echo "      View ID: ${VIEW_ID}"

# --- Step 4: Retrieve view details ---
echo "[4/9] Retrieving view details..."
VIEW_DETAILS=$(curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/view-groups/${VIEW_GROUP_ID}/views/${VIEW_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/json")

VIEW_NAME=$(echo "${VIEW_DETAILS}" | jq -r '.viewName // .name')
VIEW_GROUP_VERSION=$(echo "${VIEW_DETAILS}" | jq -r '.viewGroupVersion // .version // (.. | strings | select(test("^[0-9]+\\.[0-9]+"))) ')
DATA_CATEGORY=$(echo "${VIEW_DETAILS}" | jq -r '.dataCategory // empty')
echo "      View name:    ${VIEW_NAME}"
echo "      Group version: ${VIEW_GROUP_VERSION}"
echo "      Data category: ${DATA_CATEGORY}"

# --- Step 5: Build payload ---
echo "[5/9] Building report payload..."
REPORT_NAME="AP Radio Report $(date '+%Y-%m-%d %H:%M:%S')"
TZ_ID="America/Toronto"   # Adjust to your local IANA timezone
# fieldGroups is intentionally empty — Catalyst Center auto-selects all fields.
# Sending the extracted fieldGroups (which contains internal tableId values) causes a 500 error.
REPORT_PAYLOAD=$(jq -n \
  --arg cat  "${DATA_CATEGORY}" \
  --arg name "${REPORT_NAME}" \
  --arg gid  "${VIEW_GROUP_ID}" \
  --arg gver "${VIEW_GROUP_VERSION}" \
  --arg vname "${VIEW_NAME}" \
  --arg vid  "${VIEW_ID}" \
  --arg tz   "${TZ_ID}" \
  '{
    dataCategory: $cat,
    name: $name,
    viewGroupId: $gid,
    viewGroupVersion: $gver,
    schedule: { type: "SCHEDULE_NOW", timeZoneId: $tz },
    deliveries: [{ type: "DOWNLOAD" }],
    tags: [],
    view: {
      name: $vname,
      viewId: $vid,
      format: { formatType: "JSON", name: "JSON" },
      fieldGroups: [],
      filters: [
        {
          name: "TimeRange", displayName: "Time Range", type: "TIME_RANGE",
          value: { timeRangeOption: "LAST_7_DAYS", startDateTime: 0, endDateTime: 0, timeZoneId: $tz }
        },
        { name: "Location", displayName: "Location", type: "MULTI_SELECT_TREE", value: [] },
        { name: "Wlc", displayName: "Wireless Controller", type: "MULTI_SELECT", value: [] },
        {
          name: "SortBy", displayName: "Sort By (Descending)", type: "SINGLE_SELECT_ARRAY",
          value: [{ value: "name", displayValue: "AP Name" }]
        },
        {
          name: "Limit", displayName: "Limit", type: "SINGLE_SELECT_ARRAY",
          value: [{ value: "999999999", displayValue: "ALL" }]
        }
      ]
    }
  }')

# --- Step 6: Create report definition ---
echo "[6/9] Creating report definition..."
CREATE_RESPONSE=$(curl -sk -X POST \
  "${CC_HOST}/dna/intent/api/v1/data/reports" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json" \
  -d "${REPORT_PAYLOAD}")
REPORT_ID=$(echo "${CREATE_RESPONSE}" | jq -r '.reportId // .response.reportId')
echo "      Report ID: ${REPORT_ID}"

# --- Step 7: Get executionId from executions list ---
# SCHEDULE_NOW auto-executes the report on creation.
# The create response has executions:[] but within seconds GET /executions returns the entry.
# Do NOT POST to the execute endpoint — it returns 404 because the job already started.
echo "[7/9] Polling for execution ID..."
EXECUTION_ID=""
for i in $(seq 1 20); do
  EXECUTION_ID=$(curl -sk -X GET \
    "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions" \
    -H "X-Auth-Token: ${TOKEN}" \
    -H "Accept: application/json" \
    | jq -r '.executions[0].executionId // empty')
  if [[ -n "${EXECUTION_ID}" && "${EXECUTION_ID}" != "null" ]]; then
    echo "      Execution ID: ${EXECUTION_ID}"
    break
  fi
  echo "      Waiting for execution ID (attempt ${i})..."
  sleep 3
done
if [[ -z "${EXECUTION_ID}" || "${EXECUTION_ID}" == "null" ]]; then
  echo "ERROR: executionId never appeared after polling." >&2
  exit 1
fi

# --- Step 8: Poll execution status ---
echo "[8/9] Polling execution status (interval: ${POLL_INTERVAL}s, timeout: ${TIMEOUT}s)..."
ELAPSED=0
while [[ ${ELAPSED} -lt ${TIMEOUT} ]]; do
  STATUS_RESP=$(curl -sk -X GET \
    "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions/${EXECUTION_ID}" \
    -H "X-Auth-Token: ${TOKEN}" \
    -H "Accept: application/json")
  PROCESS_STATUS=$(echo "${STATUS_RESP}" | jq -r '.processStatus // "UNKNOWN"')
  REQUEST_STATUS=$(echo "${STATUS_RESP}" | jq -r '.requestStatus // "UNKNOWN"')
  echo "      processStatus=${PROCESS_STATUS}  requestStatus=${REQUEST_STATUS}"

  if [[ "${PROCESS_STATUS}" =~ ^(SUCCESS|COMPLETED)$ ]] || [[ "${REQUEST_STATUS}" =~ ^(SUCCESS|COMPLETED)$ ]]; then
    echo "      Execution complete."
    break
  fi
  if [[ "${PROCESS_STATUS}" =~ ^(FAILURE|FAILED|ERROR)$ ]] || [[ "${REQUEST_STATUS}" =~ ^(FAILURE|FAILED|ERROR)$ ]]; then
    echo "ERROR: Execution failed." >&2
    echo "${STATUS_RESP}" | jq . >&2
    exit 1
  fi

  sleep "${POLL_INTERVAL}"
  ELAPSED=$(( ELAPSED + POLL_INTERVAL ))
done

if [[ ${ELAPSED} -ge ${TIMEOUT} ]]; then
  echo "ERROR: Timed out after ${TIMEOUT}s." >&2
  exit 1
fi

# --- Step 9: Download report content ---
echo "[9/9] Downloading report content..."
mkdir -p "$(dirname "${OUTPUT_FILE}")"
# Use Accept: application/octet-stream — some Catalyst Center instances return 406
# with Accept: application/json on the download endpoint. The response body is
# still valid JSON text regardless of the Accept header.
curl -sk -X GET \
  "${CC_HOST}/dna/intent/api/v1/data/reports/${REPORT_ID}/executions/${EXECUTION_ID}" \
  -H "X-Auth-Token: ${TOKEN}" \
  -H "Accept: application/octet-stream" \
  | jq . | tee "${OUTPUT_FILE}"

echo ""
echo "Done. Report saved to ${OUTPUT_FILE}"
```

---

## Troubleshooting

| Symptom | Likely Cause | Resolution |
| --- | --- | --- |
| `401 Unauthorized` on any request | Token missing or expired | Re-run step 1 and refresh `TOKEN` |
| `curl: (60) SSL certificate problem` | Self-signed certificate | Add `-k` to each `curl` command or install the CA chain |
| `jq` returns `null` for `viewGroupId` | View group match pattern did not align | Inspect step 2 output and adjust the `jq` `test(...)` expression |
| `reportId` is `null` | Create report request was rejected | Print the full `CREATE_RESPONSE` and inspect the error message |
| `executionId` is empty after step 7 | Execution not yet assigned | Wait 3–5 seconds and re-poll `GET /executions` — `SCHEDULE_NOW` queues it asynchronously |
| HTTP 406 on the download step | Wrong `Accept` header for this instance | Use `Accept: application/octet-stream` instead of `Accept: application/json` |
| HTTP 412 on create report | A required filter is missing or malformed value shape | Confirm all five filters are in the payload; `SINGLE_SELECT_ARRAY` values must be `[{"value":"...","displayValue":"..."}]` arrays |
| `apDetailByRadio` is an empty array | No APs managed in this Catalyst Center cluster | Correct behaviour — the API call succeeded. Add APs to inventory to get data. |
| Status stays `IN_PROGRESS` | Large dataset or slow Catalyst Center | Increase `TIMEOUT` or wait longer between polls |
| Download returns empty or invalid JSON | Report format mismatch | Confirm `formatType` is `JSON` in step 5 payload and that the view supports it |

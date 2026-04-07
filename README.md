# Cisco Catalyst Center AP Radio Report Script

## Overview

**Cisco Catalyst Center** (formerly DNA Center) is a network management platform. It acts as the single source of truth for your network: it discovers and manages all routers, switches, and wireless access points, monitors their health, and stores historical telemetry data.

This project contains a Python script that uses Catalyst Center's **Flexible Reports API** to generate and download an **AP Radio report** as JSON. It handles the entire lifecycle automatically: it finds the right report template inside Catalyst Center, builds a valid request payload, submits the report, waits for it to finish, and downloads the result.

### What is a Flexible Report?

Catalyst Center has a built-in reporting engine. Instead of querying raw data APIs yourself, you request a named *report view* (a pre-defined data set with specific columns and filters), and Catalyst Center compiles the data for you asynchronously. The workflow is always:

1. Find the view you want (e.g. "AP Radio")
2. Create a report definition that points at that view
3. Catalyst Center executes it and stores the result
4. You download the result

This script automates all four steps so you get the data with a single command.

### What is the AP Radio Report?

Every wireless access point (AP) has one or more radios — the physical hardware that transmits and receives Wi-Fi signals. The **AP Radio** report returns a row for each radio interface across all managed APs in your network. Each row includes fields such as AP name, radio band (2.4/5/6 GHz), channel, transmit power, utilisation percentages, client counts, and controller association.

If your Catalyst Center cluster manages no APs, the report will complete successfully but the data array will be empty. **An empty result is not an error** — it means the API and the script are working correctly; there is simply no AP data to return.

## What It Does

| Capability | Description |
| --- | --- |
| Authentication | Obtains a Catalyst Center token with the documented auth endpoint |
| View discovery | Searches view groups and views dynamically instead of hard-coding IDs |
| Payload generation | Builds the flexible report request body from live view metadata |
| Report execution | Creates and executes the AP Radio report |
| JSON retrieval | Downloads report content and validates that it is JSON |
| File output | Prints JSON to stdout and optionally saves it to disk |
| Insecure mode | Supports self-signed deployments with `--insecure` |

## Prerequisites

| Requirement | Notes |
| --- | --- |
| Python | Python 3.10 or later recommended |
| Catalyst Center | Tested against the 2.3.7.9 API contract used during implementation |
| Python package | `requests` |
| Network access | The machine running the script must be able to reach your Catalyst Center instance |

## Files

| File | Purpose |
| --- | --- |
| `ap_radio_report.py` | Main CLI script |
| `requirements.txt` | Minimal Python dependency list |
| `.gitignore` | Standard local ignore rules |
| `ap_radio_report.png` | Existing reference image in the workspace |
| `ap_radio_report_flow.png` | Existing report flow reference image |

## Installation

1. Create and activate a virtual environment if you want an isolated Python environment.
2. Install the dependency:

```bash
python3 -m pip install -r requirements.txt
```

## Configuration

The script is designed to run as a single-file CLI with environment variables.

| Variable | Required | Description |
| --- | --- | --- |
| `CATALYST_CENTER_URL` | Yes | Full base URL such as `https://dnac.example.com` |
| `CATALYST_CENTER_USERNAME` | Yes | Catalyst Center username |
| `CATALYST_CENTER_PASSWORD` | Yes | Catalyst Center password |

The script also accepts the older environment variable pattern often used in DNAC examples:

| Variable | Description |
| --- | --- |
| `DNAC` | Hostname or base URL fallback |
| `DNAC_PORT` | Port fallback when `DNAC` is only a hostname |
| `DNAC_USER` | Username fallback |
| `DNAC_PASSWORD` | Password fallback |

## Command-Line Options

```bash
python3 ap_radio_report.py --help
```

Key options:

| Option | Description |
| --- | --- |
| `--report-name` | Override the generated flexible report name |
| `--view-name` | Change the discovered view name, default is `AP Radio` |
| `--group-name` | Narrow discovery to a specific view group |
| `--filter NAME=VALUE` | Supply a required report filter or override a default |
| `--timeout` | Maximum seconds to wait for completion |
| `--poll-interval` | Delay between execution checks |
| `--output` | Save the JSON report to a file |
| `--insecure` | Disable TLS verification |

## Example Usage

Set the connection details:

```bash
export CATALYST_CENTER_URL="https://dnac.example.com"
export CATALYST_CENTER_USERNAME="admin"
export CATALYST_CENTER_PASSWORD="password"
```

Run the default AP Radio workflow:

```bash
python3 ap_radio_report.py
```

Run with insecure TLS and save the output:

```bash
python3 ap_radio_report.py --insecure --output outputs/ap-radio-report.json
```

Run with a required filter override if your environment demands one:

```bash
python3 ap_radio_report.py --filter "siteHierarchy=Global/Building-1"
```

## How It Works

**Step 1 — Authenticate**

Sends the supplied username and password to Catalyst Center and retrieves a session token. Every subsequent request includes this token in the `X-Auth-Token` header.

| Method | Endpoint |
| --- | --- |
| `POST` | `/dna/system/api/v1/auth/token` |

---

**Step 2 — List view groups**

Retrieves the full list of flexible report view groups available in Catalyst Center. Each view group represents a reporting category such as Access Points, Clients, or Inventory. The list is used to find which group contains the AP Radio view.

| Method | Endpoint |
| --- | --- |
| `GET` | `/dna/intent/api/v1/data/view-groups` |

---

**Step 3 — Discover the AP Radio view**

Iterates through the view groups returned in step 2. For each candidate group it retrieves the group details to inspect the views it contains, then matches them against the target view name (default: `AP Radio`). Exact name matches take priority over case-insensitive partial matches. If `--group-name` is supplied, only groups matching that name are searched.

| Method | Endpoint |
| --- | --- |
| `GET` | `/dna/intent/api/v1/data/view-groups/{viewGroupId}` |

---

**Step 4 — Retrieve full view details**

Fetches the complete metadata for the matched AP Radio view. The response contains the supported output formats (JSON, CSV, PDF), field groups that define which data columns are available, filter definitions with their types and any required/default values, and schedule options. This data drives every decision made in step 5.

| Method | Endpoint |
| --- | --- |
| `GET` | `/dna/intent/api/v1/data/view-groups/{viewGroupId}/views/{viewId}` |

---

**Step 5 — Build the report payload**

Constructs the `createOrScheduleAReportRequest` body entirely from the metadata returned in step 4. No fields are hard-coded:

- **`dataCategory`**, **`viewGroupId`**, **`viewGroupVersion`**, and **`viewId`** are taken directly from the discovered metadata.
- **`format`** is set to `JSON` by selecting the first entry in the formats list that advertises JSON support.
- **`fieldGroups`** is sent as an empty array, which instructs Catalyst Center to include all available fields by default.
- **`filters`** is populated only for filters marked as required in the view metadata. If a required filter exposes a default value it is used automatically; otherwise the script raises an actionable error prompting use of `--filter NAME=VALUE`.

No API call is made in this step.

---

**Step 6 — Create the report definition**

Submits the assembled payload to create the flexible report definition in Catalyst Center. The response includes a `reportId` which identifies this report for all subsequent steps.

> **`SCHEDULE_NOW` auto-executes on creation.** The create response returns `"executions": []` at the moment of creation, but the execution is already running. Within a few seconds `GET /executions` returns an entry with the `executionId`. The script polls this endpoint until the ID appears, then proceeds to status polling. No separate POST to the execute endpoint is needed — it returns 404 on this instance.

| Method | Endpoint |
| --- | --- |
| `POST` | `/dna/intent/api/v1/data/reports` |

---

**Step 7 — Wait for execution**

`SCHEDULE_NOW` auto-executes the report on creation. The create response has `executions: []` but within seconds `GET /reports/{reportId}/executions` returns an entry with the `executionId`. The script polls this endpoint until the ID appears, then proceeds to status polling. No separate execute call is needed.

---

**Step 8 — Poll execution status**

Repeatedly checks the execution status until it reaches a terminal state. The script polls on the interval set by `--poll-interval` (default: 10 seconds) and exits with an error if `--timeout` (default: 900 seconds) is exceeded. It checks `processStatus` and `requestStatus` in the response; `SUCCESS` or `COMPLETED` signals readiness, while `FAILURE`, `FAILED`, or `ERROR` raises an immediate error. If the primary endpoint fails, the script falls back to listing all executions for the report to locate the matching entry.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/dna/intent/api/v1/data/reports/{reportId}/executions/{executionId}` | Primary status check |
| `GET` | `/dna/data/api/v1/flexible-report/report/{reportId}/executions` | Fallback status listing |

---

**Step 9 — Download and output the report content**

Fetches the completed report content once execution succeeds. The response JSON is an object with a `filters` summary array and an `apDetailByRadio` data array. The script validates the response is parseable JSON, pretty-prints it to stdout, and optionally saves it to the file path specified by `--output`.

Note that this endpoint may require `Accept: application/octet-stream` rather than `Accept: application/json` on some Catalyst Center instances — it serves the file as a download regardless of format. The script handles both cases automatically.

| Method | Endpoint |
| --- | --- |
| `GET` | `/dna/intent/api/v1/data/reports/{reportId}/executions/{executionId}` |

## Expected Output

Successful execution prints pretty-formatted JSON similar to the following:

```json
[
  {
    "apName": "ap-floor1-01",
    "radioBand": "5 GHz",
    "channel": 36,
    "powerLevel": 4
  }
]
```

## Troubleshooting

| Symptom | Likely Cause | Resolution |
| --- | --- | --- |
| Authentication fails | Wrong credentials or URL | Verify the URL, username, password, and reachability |
| `apDetailByRadio` is an empty array | No APs are managed in your Catalyst Center cluster | This is **correct and expected** — the script worked. Add APs to inventory to see data. |
| Multiple AP Radio matches found | More than one view matched the requested name | Re-run with `--group-name` to narrow the search |
| HTTP 412 filter validation error | A required filter is missing or malformed | Confirm all five AP Radio filters are in the payload with correct value shapes. Check the `--filter` options. |
| HTTP 500 on create report | Payload structure mismatch | Ensure `schedule`, `deliveries`, `tags`, and `fieldGroups` are all present with correct types |
| HTTP 406 on content download | Wrong Accept header | Use `Accept: application/octet-stream` instead of `Accept: application/json` for the download endpoint |
| Required filter error | The live view requires an input with no default | Re-run with one or more `--filter NAME=VALUE` options |
| TLS certificate error | Self-signed or private CA certificate | Re-run with `--insecure` or install the correct CA chain |
| Status stays `IN_PROGRESS` for many minutes | Large dataset or slow Catalyst Center | Increase `--timeout` or wait longer |

## Understanding the Output

The AP Radio report JSON is returned as an object, not a flat array. The top-level keys are:

| Key | Type | Description |
| --- | --- | --- |
| `filters` | array | A summary of the filter values that were applied when the report ran |
| `apDetailByRadio` | array | One object per radio interface per AP. **Empty if no APs are managed.** |

Example response when APs are present:

```json
{
  "filters": [
    { "name": "startTime", "displayName": "Start Time", "values": ["2026-03-31 06:24:55 PM EDT"] },
    { "name": "endTime",   "displayName": "End Time",   "values": ["2026-04-07 06:24:55 PM EDT"] },
    { "name": "Location",  "displayName": "Location",   "values": [] },
    { "name": "SortBy",    "displayName": "Sort By (Descending)", "values": ["AP Name"] }
  ],
  "apDetailByRadio": [
    {
      "name": "AP-Floor1-01",
      "frequency": "5 GHz",
      "channels": "36",
      "txPower": 17,
      "radioUtil_max": 12.5,
      "radioClientCount_max": 8
    }
  ]
}
```

Example response when **no APs are managed** in the cluster (this is correct and expected):

```json
{
  "filters": [
    { "name": "startTime", "displayName": "Start Time", "values": ["..."] },
    { "name": "endTime",   "displayName": "End Time",   "values": ["..."] }
  ],
  "apDetailByRadio": []
}
```

> A `processStatus` of `SUCCESS` combined with an empty `apDetailByRadio` array means everything worked. Add APs to your Catalyst Center inventory to get populated results.

## Known API Behaviours (Learned from Live Testing)

These are quirks discovered during testing against a real Catalyst Center 2.3.7.9 instance that are not obvious from the documentation alone.

| Behaviour | Details |
| --- | --- |
| `SCHEDULE_NOW` auto-executes on creation | When you POST a report with `"schedule": {"type": "SCHEDULE_NOW"}`, Catalyst Center immediately starts execution. The create response shows `"executions": []` but the job is already running. Poll `GET /reports/{reportId}/executions` until `executions[0].executionId` appears. Do not POST to the `/execute` endpoint — it returns 404 because the job already started. |
| `dataCategory` comes from the view group `category` field | The view group list returns a `category` field (e.g. `"AP"`), not `dataCategory`. The script maps this automatically. |
| `viewGroupVersion` is not always returned | On some Catalyst Center instances the view metadata does not include `viewGroupVersion`. The script defaults to `"2.0.0"` which is correct for 2.3.7.x. |
| All filters must be included | The create-report API requires every filter defined by the view to be present in the payload, even optional ones with empty values. Omitting them causes a 412 validation error. |
| `SINGLE_SELECT_ARRAY` values must be objects | Values for `SINGLE_SELECT_ARRAY` filters must be arrays of `{"value": ..., "displayValue": ...}` objects, not plain strings. |
| Self-signed certificates are common | Most enterprise Catalyst Center deployments use self-signed TLS certificates. Always use `--insecure` or provide the CA chain for private deployments. |

## Notes

The script does not use the Cisco SDK. All API operations are implemented directly with `requests`, which keeps the workflow aligned with the raw HTTP requirement.
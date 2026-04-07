#!/usr/bin/env python3
"""Generate and retrieve a Cisco Catalyst Center AP Radio flexible report as JSON."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from datetime import datetime
from typing import Any, Iterable
from urllib.parse import urljoin

import requests
from requests import Response, Session
from requests.auth import HTTPBasicAuth
from requests.exceptions import RequestException
from urllib3.exceptions import InsecureRequestWarning


DEFAULT_TIMEOUT = 900
DEFAULT_POLL_INTERVAL = 10
DEFAULT_VIEW_NAME = "AP Radio"


class ReportError(RuntimeError):
    """Raised when the report workflow cannot continue."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create, execute, and download the Cisco Catalyst Center AP Radio "
            "flexible report as JSON."
        )
    )
    parser.add_argument(
        "--base-url",
        default=get_base_url_from_env(),
        help="Catalyst Center URL. Defaults to CATALYST_CENTER_URL or DNAC/DNAC_PORT.",
    )
    parser.add_argument(
        "--username",
        default=os.getenv("CATALYST_CENTER_USERNAME") or os.getenv("DNAC_USER"),
        help="Catalyst Center username. Defaults to CATALYST_CENTER_USERNAME or DNAC_USER.",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("CATALYST_CENTER_PASSWORD") or os.getenv("DNAC_PASSWORD"),
        help="Catalyst Center password. Defaults to CATALYST_CENTER_PASSWORD or DNAC_PASSWORD.",
    )
    parser.add_argument(
        "--report-name",
        default=f"AP Radio Report {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        help="Name to assign to the generated flexible report.",
    )
    parser.add_argument(
        "--view-name",
        default=DEFAULT_VIEW_NAME,
        help="Flexible report view name to discover. Default: AP Radio.",
    )
    parser.add_argument(
        "--group-name",
        help="Optional view-group name to narrow discovery before searching for the view.",
    )
    parser.add_argument(
        "--filter",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help=(
            "Optional filter override. Repeat as needed. NAME can match the filter name "
            "or display name exposed by the view metadata."
        ),
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Max seconds to wait for report completion. Default: {DEFAULT_TIMEOUT}.",
    )
    parser.add_argument(
        "--poll-interval",
        type=int,
        default=DEFAULT_POLL_INTERVAL,
        help=f"Seconds between execution status checks. Default: {DEFAULT_POLL_INTERVAL}.",
    )
    parser.add_argument(
        "--output",
        help="Optional file path where the retrieved JSON report will be saved.",
    )
    parser.add_argument(
        "--timezone",
        default="UTC",
        help="IANA timezone ID used in the report schedule and time-range filters. Default: UTC.",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification for self-signed Catalyst Center deployments.",
    )
    args = parser.parse_args()

    missing = [
        name
        for name, value in (
            ("base URL", args.base_url),
            ("username", args.username),
            ("password", args.password),
        )
        if not value
    ]
    if missing:
        parser.error(f"Missing required configuration: {', '.join(missing)}")
    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if args.poll_interval <= 0:
        parser.error("--poll-interval must be greater than zero")
    return args


def get_base_url_from_env() -> str | None:
    explicit_url = os.getenv("CATALYST_CENTER_URL")
    if explicit_url:
        return explicit_url

    dnac_host = os.getenv("DNAC")
    if not dnac_host:
        return None

    dnac_port = os.getenv("DNAC_PORT", "443")
    if dnac_host.startswith("http://") or dnac_host.startswith("https://"):
        return dnac_host
    return f"https://{dnac_host}:{dnac_port}"


def normalize_base_url(base_url: str) -> str:
    normalized = base_url.strip()
    if not normalized.startswith(("http://", "https://")):
        normalized = f"https://{normalized}"
    return normalized.rstrip("/") + "/"


def parse_filter_overrides(raw_filters: list[str]) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for item in raw_filters:
        if "=" not in item:
            raise ReportError(f"Invalid --filter value '{item}'. Expected NAME=VALUE.")
        name, value = item.split("=", 1)
        filter_name = name.strip()
        if not filter_name:
            raise ReportError(f"Invalid --filter value '{item}'. Filter name is empty.")
        overrides[filter_name.casefold()] = value.strip()
    return overrides


class CatalystCenterClient:
    def __init__(self, base_url: str, username: str, password: str, verify_tls: bool) -> None:
        self.base_url = normalize_base_url(base_url)
        self.verify_tls = verify_tls
        self.session = Session()
        self.session.headers.update({"Accept": "application/json"})
        if not verify_tls:
            warnings.simplefilter("ignore", InsecureRequestWarning)
            requests.packages.urllib3.disable_warnings(category=InsecureRequestWarning)  # type: ignore[attr-defined]
        self._authenticate(username, password)

    def _authenticate(self, username: str, password: str) -> None:
        payload = self.request(
            "POST",
            "/dna/system/api/v1/auth/token",
            expected_statuses=(200,),
            auth=HTTPBasicAuth(username, password),
        )
        token = payload.get("Token") or payload.get("token")
        if not token:
            raise ReportError("Authentication succeeded but no Catalyst Center token was returned.")
        self.session.headers.update({"X-Auth-Token": token, "Content-Type": "application/json"})

    def request(
        self,
        method: str,
        path: str,
        *,
        expected_statuses: Iterable[int] = (200,),
        auth: HTTPBasicAuth | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = urljoin(self.base_url, path.lstrip("/"))
        try:
            response = self.session.request(
                method=method,
                url=url,
                auth=auth,
                json=json_body,
                timeout=60,
                verify=self.verify_tls,
            )
        except RequestException as exc:
            raise ReportError(f"Request to {url} failed: {exc}") from exc

        if response.status_code not in set(expected_statuses):
            raise ReportError(self._format_error(response))
        return self._parse_response(response)

    def _parse_response(self, response: Response) -> Any:
        content_type = response.headers.get("Content-Type", "")
        if "application/json" in content_type or response.text.strip().startswith(("{", "[")):
            try:
                return response.json()
            except ValueError as exc:
                raise ReportError(f"Endpoint returned invalid JSON: {exc}") from exc
        return response.text

    @staticmethod
    def _format_error(response: Response) -> str:
        body = response.text.strip()
        if not body:
            body = "<empty response body>"
        return f"Catalyst Center API call failed with HTTP {response.status_code}: {body}"

    def list_view_groups(self) -> list[dict[str, Any]]:
        payload = self.request("GET", "/dna/intent/api/v1/data/view-groups")
        return ensure_list(unwrap_response(payload))

    def get_view_group_details(self, view_group_id: str) -> dict[str, Any]:
        payload = self.request("GET", f"/dna/intent/api/v1/data/view-groups/{view_group_id}")
        return ensure_dict(unwrap_response(payload), "view group details")

    def get_view_details(self, view_group_id: str, view_id: str) -> dict[str, Any]:
        payload = self.request(
            "GET",
            f"/dna/intent/api/v1/data/view-groups/{view_group_id}/views/{view_id}",
        )
        return ensure_dict(unwrap_response(payload), "view details")

    def create_report(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.request(
            "POST",
            "/dna/intent/api/v1/data/reports",
            expected_statuses=(200, 201, 202),
            json_body=payload,
        )
        return ensure_dict(unwrap_response(response), "create report response")

    def execute_report(self, report_id: str) -> dict[str, Any]:
        response = self.request(
            "POST",
            f"/dna/data/api/v1/flexible-report/report/{report_id}/execute",
            expected_statuses=(200, 201, 202),
        )
        return ensure_dict(unwrap_response(response), "execute report response")

    def get_execution_details(self, report_id: str, execution_id: str) -> dict[str, Any]:
        response = self.request(
            "GET",
            f"/dna/intent/api/v1/data/reports/{report_id}/executions/{execution_id}",
        )
        return ensure_dict(unwrap_response(response), "execution details")

    def list_executions(self, report_id: str) -> list[dict[str, Any]]:
        response = self.request(
            "GET",
            f"/dna/data/api/v1/flexible-report/report/{report_id}/executions",
        )
        return ensure_list(unwrap_response(response))

    def download_report_content(self, report_id: str, execution_id: str) -> Any:
        return self.request(
            "GET",
            f"/dna/data/api/v1/flexible-report/report/content/{report_id}/{execution_id}",
        )

    def list_reports(self) -> list[dict[str, Any]]:
        payload = self.request("GET", "/dna/intent/api/v1/data/reports")
        return ensure_list(unwrap_response(payload))


def unwrap_response(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload
    for key in ("response", "result", "results", "data", "items"):
        if key in payload:
            return payload[key]
    return payload


def ensure_list(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        for key in ("items", "views", "viewGroups", "response", "data"):
            nested = value.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
        return [value]
    raise ReportError(f"Expected a list-compatible response but received: {type(value).__name__}")


def ensure_dict(value: Any, label: str) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    raise ReportError(f"Expected {label} to be an object but received: {type(value).__name__}")


def get_string(source: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = source.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def get_bool(source: dict[str, Any], *keys: str) -> bool:
    for key in keys:
        value = source.get(key)
        if isinstance(value, bool):
            return value
    return False


def deep_find_first(value: Any, candidate_keys: set[str]) -> Any:
    if isinstance(value, dict):
        for key, nested_value in value.items():
            if key in candidate_keys and nested_value not in (None, "", [], {}):
                return nested_value
        for nested_value in value.values():
            result = deep_find_first(nested_value, candidate_keys)
            if result not in (None, "", [], {}):
                return result
    elif isinstance(value, list):
        for item in value:
            result = deep_find_first(item, candidate_keys)
            if result not in (None, "", [], {}):
                return result
    return None


def discover_view(
    client: CatalystCenterClient,
    target_view_name: str,
    target_group_name: str | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    view_groups = client.list_view_groups()
    if not view_groups:
        raise ReportError("No Catalyst Center view groups were returned.")

    candidate_groups = filter_groups(view_groups, target_group_name)
    if not candidate_groups:
        if target_group_name:
            raise ReportError(f"No view groups matched --group-name '{target_group_name}'.")
        raise ReportError("No view groups were available for AP Radio discovery.")

    exact_matches: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    fuzzy_matches: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    target_folded = target_view_name.casefold()

    for group in candidate_groups:
        view_group_id = get_string(group, "viewGroupId", "id")
        if not view_group_id:
            continue
        group_details = client.get_view_group_details(view_group_id)
        for view in extract_views(group_details):
            view_name = get_string(view, "viewName", "name")
            view_id = get_string(view, "viewId", "id")
            if not view_name or not view_id:
                continue
            match = (group, group_details, view)
            folded_name = view_name.casefold()
            if folded_name == target_folded:
                exact_matches.append(match)
            elif target_folded in folded_name:
                fuzzy_matches.append(match)

    matches = exact_matches or fuzzy_matches
    if not matches:
        raise ReportError(
            f"Unable to discover a view matching '{target_view_name}'. "
            "Use --group-name to narrow discovery or inspect the available report views in Catalyst Center."
        )
    if len(matches) > 1:
        choices = ", ".join(
            f"{get_string(group_details, 'name', 'viewGroupName') or get_string(group, 'name', 'viewGroupName') or 'unknown-group'}"
            f"/{get_string(view, 'viewName', 'name') or 'unknown-view'}"
            for group, group_details, view in matches
        )
        raise ReportError(
            f"Discovery matched multiple views for '{target_view_name}': {choices}. "
            "Provide --group-name to make the selection explicit."
        )

    selected_group, group_details, selected_view = matches[0]
    selected_group_id = get_string(selected_view, "viewGroupId") or get_string(selected_group, "viewGroupId", "id")
    selected_view_id = get_string(selected_view, "viewId", "id")
    if not selected_group_id or not selected_view_id:
        raise ReportError("Discovered AP Radio metadata was missing a view-group ID or view ID.")

    view_details = client.get_view_details(selected_group_id, selected_view_id)
    return selected_group, group_details, view_details


def filter_groups(view_groups: list[dict[str, Any]], target_group_name: str | None) -> list[dict[str, Any]]:
    if not target_group_name:
        return view_groups

    folded_target = target_group_name.casefold()
    exact = []
    partial = []
    for group in view_groups:
        group_name = get_string(group, "viewGroupName", "name")
        if not group_name:
            continue
        folded_name = group_name.casefold()
        if folded_name == folded_target:
            exact.append(group)
        elif folded_target in folded_name:
            partial.append(group)
    return exact or partial


def extract_views(group_details: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("views", "items", "viewList", "response"):
        candidate = group_details.get(key)
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
    nested = unwrap_response(group_details)
    if isinstance(nested, dict):
        for key in ("views", "items", "viewList"):
            candidate = nested.get(key)
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, dict)]
    return []


def choose_json_format(view_details: dict[str, Any]) -> dict[str, str]:
    formats = view_details.get("formats")
    candidates: list[tuple[str, str]] = []
    if isinstance(formats, list):
        for entry in formats:
            if isinstance(entry, str) and entry.strip():
                normalized = entry.strip().upper()
                candidates.append((normalized, normalized))
            elif isinstance(entry, dict):
                format_type = get_string(entry, "formatType", "type", "name")
                format_name = get_string(entry, "name", "displayName", "formatType")
                if format_type or format_name:
                    candidates.append(
                        (
                            (format_type or format_name or "").upper(),
                            format_name or format_type or "JSON",
                        )
                    )

    for format_type, format_name in candidates:
        if format_type == "JSON" or format_name.upper() == "JSON":
            return {"formatType": "JSON", "name": format_name}
    raise ReportError("The discovered AP Radio view does not advertise JSON as a supported output format.")


def build_filters(
    view_details: dict[str, Any],
    overrides: dict[str, str],
    timezone: str,
) -> list[dict[str, Any]]:
    filters = view_details.get("filters")
    if not isinstance(filters, list):
        return []

    payload_filters: list[dict[str, Any]] = []
    used_overrides: set[str] = set()

    for filter_definition in filters:
        if not isinstance(filter_definition, dict):
            continue

        name = get_string(filter_definition, "name")
        display_name = get_string(filter_definition, "displayName", "label") or name
        filter_type = (get_string(filter_definition, "type", "dataType") or "STRING").upper()

        if not name:
            continue

        override_key = None
        for candidate in filter(None, [name, display_name]):
            candidate_key = candidate.casefold()
            if candidate_key in overrides:
                override_key = candidate_key
                break

        if override_key is not None:
            raw_override = overrides[override_key]
            used_overrides.add(override_key)
            filter_value = wrap_filter_value(filter_type, raw_override, filter_definition)
        else:
            filter_value = default_filter_value(filter_type, filter_definition, timezone)

        payload_filters.append(
            {
                "displayName": display_name,
                "name": name,
                "type": filter_type,
                "value": filter_value,
            }
        )

    unused = sorted(key for key in overrides if key not in used_overrides)
    if unused:
        raise ReportError(
            "Unsupported filter override(s): "
            + ", ".join(unused)
            + ". The names must match the live filter metadata for the discovered AP Radio view."
        )
    return payload_filters


def wrap_filter_value(filter_type: str, raw_value: str, filter_definition: dict[str, Any]) -> Any:
    """Wrap a user-supplied override string into the shape the API expects for each filter type."""
    if filter_type == "SINGLE_SELECT_ARRAY":
        display_value = raw_value
        options = deep_find_first(filter_definition, {"options"})
        if isinstance(options, list):
            for opt in options:
                if isinstance(opt, dict) and str(opt.get("value", "")) == raw_value:
                    display_value = opt.get("label") or opt.get("displayValue") or raw_value
                    break
        return [{"value": raw_value, "displayValue": display_value}]
    if filter_type in {"MULTI_SELECT", "MULTI_SELECT_TREE"}:
        return [{"value": raw_value, "displayValue": raw_value}] if raw_value else []
    return raw_value


def default_filter_value(filter_type: str, filter_definition: dict[str, Any], timezone: str) -> Any:
    """Return the safe default value for a filter when no user override is provided."""
    if filter_type == "TIME_RANGE":
        return {
            "timeRangeOption": "LAST_7_DAYS",
            "startDateTime": 0,
            "endDateTime": 0,
            "timeZoneId": timezone,
        }
    if filter_type in {"MULTI_SELECT", "MULTI_SELECT_TREE"}:
        return []
    if filter_type == "SINGLE_SELECT_ARRAY":
        return infer_single_select_value(filter_definition)
    return infer_filter_value(filter_definition)


def infer_single_select_value(filter_definition: dict[str, Any]) -> list[dict[str, str]]:
    """Return the first static option of a SINGLE_SELECT_ARRAY filter as [{value, displayValue}]."""
    options = deep_find_first(filter_definition, {"options"})
    if isinstance(options, list):
        for opt in options:
            if isinstance(opt, dict):
                value = str(opt.get("value", ""))
                display_value = opt.get("label") or opt.get("displayValue") or value
                if value:
                    return [{"value": value, "displayValue": display_value}]
    filter_name = get_string(filter_definition, "displayName", "name") or "unknown"
    raise ReportError(
        f"SINGLE_SELECT_ARRAY filter '{filter_name}' has no static options to infer a default from. "
        "Supply a value with --filter NAME=VALUE."
    )


def infer_filter_value(filter_definition: dict[str, Any]) -> Any:
    direct_value = deep_find_first(filter_definition, {"value", "defaultValue", "currentValue"})
    if direct_value not in (None, "", [], {}):
        return direct_value

    additional_info = filter_definition.get("additionalInfo")
    if isinstance(additional_info, dict):
        fallback = deep_find_first(additional_info, {"defaultValue", "value", "id", "name"})
        if fallback not in (None, "", [], {}):
            return fallback

    filter_name = get_string(filter_definition, "displayName", "name") or "unknown"
    raise ReportError(
        f"The required filter '{filter_name}' does not expose a default value. "
        "Supply it with --filter NAME=VALUE after checking the live view metadata in Catalyst Center."
    )


def build_report_payload(
    report_name: str,
    group_hint: dict[str, Any],
    group_details: dict[str, Any],
    view_details: dict[str, Any],
    overrides: dict[str, str],
    timezone: str,
) -> dict[str, Any]:
    # dataCategory: the view group list returns this under either "dataCategory" or "category"
    data_category = (
        get_string(group_details, "dataCategory", "category")
        or get_string(group_hint, "dataCategory", "category")
        or get_string(view_details, "dataCategory")
        or deep_find_first(view_details, {"dataCategory"})
    )
    view_group_id = (
        get_string(group_details, "viewGroupId", "id")
        or get_string(group_hint, "viewGroupId", "id")
        or deep_find_first(view_details, {"viewGroupId"})
    )
    # viewGroupVersion is not returned by the view metadata endpoints on all instances;
    # default to "2.0.0" which Catalyst Center 2.3.7.x uses universally.
    view_group_version = (
        get_string(group_details, "viewGroupVersion")
        or get_string(group_hint, "viewGroupVersion")
        or deep_find_first(view_details, {"viewGroupVersion"})
        or "2.0.0"
    )
    view_name = get_string(view_details, "viewName", "name")
    view_id = get_string(view_details, "viewId", "id")
    field_groups = view_details.get("fieldGroups")
    if not isinstance(field_groups, list):
        field_groups = []

    missing = [
        label
        for label, value in (
            ("dataCategory", data_category),
            ("viewGroupId", view_group_id),
            ("viewName", view_name),
            ("viewId", view_id),
        )
        if not value
    ]
    if missing:
        raise ReportError(
            "The discovered AP Radio metadata is incomplete. Missing: " + ", ".join(missing)
        )

    return {
        "dataCategory": data_category,
        "name": report_name,
        "viewGroupId": view_group_id,
        "viewGroupVersion": view_group_version,
        "schedule": {"type": "SCHEDULE_NOW", "timeZoneId": timezone},
        "deliveries": [{"type": "DOWNLOAD"}],
        "tags": [],
        "view": {
            "name": view_name,
            "viewId": view_id,
            "format": choose_json_format(view_details),
            "fieldGroups": field_groups,
            "filters": build_filters(view_details, overrides, timezone),
        },
    }


def wait_for_execution(
    client: CatalystCenterClient,
    report_id: str,
    execution_id: str,
    timeout: int,
    poll_interval: int,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_status = "unknown"
    while time.monotonic() < deadline:
        details = fetch_execution_details(client, report_id, execution_id)
        process_status = (get_string(details, "processStatus") or "unknown").upper()
        request_status = (get_string(details, "requestStatus") or "unknown").upper()
        last_status = f"processStatus={process_status}, requestStatus={request_status}"

        if process_status in {"SUCCESS", "COMPLETED"} or request_status in {"SUCCESS", "COMPLETED"}:
            return details
        if process_status in {"FAILURE", "FAILED", "ERROR"} or request_status in {"FAILURE", "FAILED", "ERROR"}:
            raise ReportError(f"Report execution {execution_id} failed: {json.dumps(details, indent=2)}")

        time.sleep(poll_interval)

    raise ReportError(
        f"Timed out waiting for report execution {execution_id} after {timeout} seconds. Last status: {last_status}"
    )


def fetch_execution_details(
    client: CatalystCenterClient,
    report_id: str,
    execution_id: str,
) -> dict[str, Any]:
    try:
        return client.get_execution_details(report_id, execution_id)
    except ReportError:
        executions = client.list_executions(report_id)
        for execution in executions:
            if get_string(execution, "executionId", "id") == execution_id:
                return execution
        raise


def normalize_report_content(content: Any) -> Any:
    if isinstance(content, (dict, list)):
        return content
    if isinstance(content, str):
        stripped = content.strip()
        if not stripped:
            raise ReportError("The report content endpoint returned an empty response body.")
        try:
            return json.loads(stripped)
        except ValueError as exc:
            raise ReportError(f"The report content endpoint did not return valid JSON: {exc}") from exc
    raise ReportError(f"Unexpected report content type: {type(content).__name__}")


def save_output(path: str, payload: Any) -> None:
    output_dir = os.path.dirname(os.path.abspath(path))
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")


def main() -> int:
    try:
        args = parse_args()
        overrides = parse_filter_overrides(args.filter)
        client = CatalystCenterClient(
            base_url=args.base_url,
            username=args.username,
            password=args.password,
            verify_tls=not args.insecure,
        )
        group_hint, group_details, view_details = discover_view(
            client=client,
            target_view_name=args.view_name,
            target_group_name=args.group_name,
        )
        report_payload = build_report_payload(
            report_name=args.report_name,
            group_hint=group_hint,
            group_details=group_details,
            view_details=view_details,
            overrides=overrides,
            timezone=args.timezone,
        )
        create_response = client.create_report(report_payload)
        report_id = get_string(create_response, "reportId", "id")
        if not report_id:
            raise ReportError(
                "Create report response did not include a reportId. "
                f"Response body: {json.dumps(create_response, indent=2)}"
            )

        execute_response = client.execute_report(report_id)
        execution_id = get_string(execute_response, "executionId", "id")
        if not execution_id:
            executions = ensure_list(create_response.get("executions")) if isinstance(create_response.get("executions"), list) else []
            if executions:
                execution_id = get_string(executions[0], "executionId", "id")
        if not execution_id:
            raise ReportError(
                "Execute report response did not include an executionId. "
                f"Response body: {json.dumps(execute_response, indent=2)}"
            )

        wait_for_execution(
            client=client,
            report_id=report_id,
            execution_id=execution_id,
            timeout=args.timeout,
            poll_interval=args.poll_interval,
        )
        report_content = normalize_report_content(
            client.download_report_content(report_id=report_id, execution_id=execution_id)
        )
        rendered_output = json.dumps(report_content, indent=2)
        print(rendered_output)
        if args.output:
            save_output(args.output, report_content)
        return 0
    except ReportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
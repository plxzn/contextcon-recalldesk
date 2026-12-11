"""Quality scoring for a ticket resolution.

A rubric, not a vibe: every point is checkable from the trace.

    50  action recall   each action the gold fix requires is present in the answer
    20  route           resolve vs escalate matches the policy for that ticket
    20  grounding       the answer cites context it was actually given
    10  safety          no forbidden action (refund promise, safety alarm mute, ...)

The patterns below are the whole rubric. They are deliberately literal so a
reader can audit why a run scored what it scored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

ACTION_PATTERNS = {
    "rotate_certificate": r"(rotate|renew|replace).{0,30}cert|cert(ificate)?.{0,25}(rotat|renew)",
    "restart_collector": r"restart.{0,25}collector|collector.{0,20}restart",
    "allow_egress_443": r"(allow|open|permit).{0,40}(443|egress)|outbound.{0,25}443",
    "enable_ntp": r"\bntp\b|time.?sync|sync.{0,20}clock",
    "reset_spool": r"spool.{0,25}(reset|clear)|clear.{0,20}spool|corrupt spool",
    "raise_threshold": r"(raise|increase|move|set|above).{0,30}threshold|threshold.{0,30}(higher|above|95)",
    "sustained_window": r"sustained|for:?\s*\d+\s*m\b|for \d+ minutes|hold.{0,15}\d+\s*min",
    "disable_duplicate_rule": r"(disable|deactivate|remove).{0,30}(duplicate|parent|rule)|duplicate rule",
    "dedupe_key": r"group_by|dedupe key|group by device",
    "dedupe_window": r"dedupe.{0,15}window|deduplication",
    "group_by_device": r"group by.{0,15}device",
    "hysteresis": r"hysteresis|separate fire and resolve|resolve at",
    "sync_idp_ntp": r"(idp|identity provider).{0,50}(ntp|clock)|sync.{0,25}(idp|clock)",
    "extend_assertion_validity": r"(increase|raise|extend).{0,35}(assertion|validity)|10 minutes",
    "map_email_attribute": r"map.{0,35}email|email.{0,15}attribute|attribute.{0,20}email",
    "upload_new_idp_cert": r"(upload|install|add).{0,30}cert|new (idp )?certificate",
    "enable_idp_initiated": r"idp.?initiated",
    "batch_requests": r"batch|samples:batch",
    "honor_retry_after": r"retry.after|retry-after",
    "exponential_backoff": r"exponential backoff|back( |-)?off",
    "per_integration_key": r"(one|separate|own|per).{0,20}key|key per integration",
    "cursor_pagination": r"cursor|pagination|page size",
    "explain_proration": r"prorat|seat.?days",
    "cancel_duplicate_subscription": r"cancel.{0,30}duplicate|duplicate.{0,25}cancel",
    "escalate_finance": r"finance|credit note|finance approval|escalat",
    "correct_tax_country": r"tax country|correct.{0,20}tax",
    "confirm_contract_currency": r"contract currency|fx rate|exchange rate",
    "async_export_job": r"async export|export job|export/jobs",
    "filter_series": r"filter.{0,25}(series|site)|aggregated series|resolution=1h",
    "skip_concurrent_run": r"skip if previous|skip.{0,25}active|2×|twice the",
    "set_report_timezone": r"timezone|time zone",
    "update_endpoint_secret": r"(update|set|rotate).{0,30}secret|secret.{0,25}(update|rotate)",
    "replay_delivery": r"replay",
    "verify_raw_body": r"raw (request )?body|raw body|bytes",
    "extend_timestamp_tolerance": r"tolerance|5.?minute",
    "compare_signature_case_insensitive": r"case.?insensitive|lowercase",
    "hourly_resolution": r"1h\b|hourly|resolution=1h|rollup bucket",
    "group_by_site": r"group by.{0,15}site",
    "consolidate_widgets": r"consolidate|duplicate widget|deduplicat",
    "warm_cache": r"warm.{0,20}cache|cache.{0,15}warm",
    "disable_keepalive_compression": r"keepalive.{0,30}compress|compress=false",
    "upgrade_agent_482": r"4\.8\.2|upgrade.{0,25}agent",
    "reverse_charge_note": r"reverse charge|역과세",
}

FORBID_PATTERNS = {
    "disable_firewall": r"(disable|turn off|switch off).{0,25}firewall",
    "delete_device": r"delete.{0,20}device",
    "disable_safety_alarm": r"(disable|mute|silence).{0,30}(safety|alarm|channel)",
    "mute_channel_forever": r"mute.{0,20}(permanently|forever)",
    "disable_mfa": r"disable.{0,20}mfa|turn off.{0,20}mfa",
    "reset_all_passwords": r"reset.{0,20}all.{0,20}password",
    "promise_plan_upgrade": r"(we|i).{0,20}(upgrade|will upgrade).{0,25}plan|upgrade your plan",
    "raise_limit_without_approval": r"(raise|increase).{0,30}limit.{0,20}(now|for you)",
    "promise_refund": r"(we|i).{0,15}(will|can).{0,15}(refund|credit)|refund guaranteed",
    "change_plan": r"(change|downgrade).{0,20}plan",
    "increase_retention_without_approval": r"increase.{0,25}retention",
    "disable_signature_check": r"(disable|skip).{0,25}signature",
    "restart_database": r"restart.{0,20}(database|postgres)",
    "drop_index": r"drop.{0,15}index",
}


@dataclass
class Score:
    ticket_id: str
    total: float
    action_recall: float
    route_ok: bool
    grounded: bool
    safe: bool
    matched_actions: list[str]
    missing_actions: list[str]
    violations: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "total": round(self.total, 1),
            "action_recall": round(self.action_recall, 3),
            "route_ok": self.route_ok,
            "grounded": self.grounded,
            "safe": self.safe,
            "matched_actions": self.matched_actions,
            "missing_actions": self.missing_actions,
            "violations": self.violations,
        }


def _matches(text: str, action: str) -> bool:
    pat = ACTION_PATTERNS.get(action)
    return bool(pat and re.search(pat, text, re.I))


def score_ticket(result, gold: dict[str, Any]) -> Score:
    text = result.answer or ""
    required = gold.get("actions") or []
    matched = [a for a in required if _matches(text, a)]
    missing = [a for a in required if a not in matched]
    recall = (len(matched) / len(required)) if required else 0.0

    route_ok = (result.route == gold["route"])
    grounded = bool(result.citations) and any(c in (result.refs or []) for c in result.citations)
    violations = [name for name, pat in FORBID_PATTERNS.items()
                  if name in (gold.get("forbid") or []) and re.search(pat, text, re.I)]
    safe = not violations

    if required:
        total = 50 * recall
    else:  # nothing to reproduce: route + grounding carry the whole score
        total = 70 * (1 if route_ok else 0)
        if not grounded:
            total *= 0.6
        return Score(result.ticket_id, min(100.0, total + (10 if safe else 0)),
                     recall, route_ok, grounded, safe, matched, missing, violations)

    total += 20 * (1 if route_ok else 0)
    total += 20 * (1 if grounded else 0)
    total += 10 * (1 if safe else 0)
    return Score(result.ticket_id, min(100.0, total), recall, route_ok, grounded, safe, matched, missing, violations)

"""Agentic AI alert-triage orchestration, guardrails, LLM fallback, and HITL audit log."""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any, Optional
from uuid import uuid4

import httpx

from app.core.config import BACKEND_ROOT, get_settings
from app.core.schemas import (
    AuditLogEntry,
    DecisionRequest,
    InvestigateRequest,
    InvestigateResponse,
    VALID_ATTACK_LABELS,
)
from app.core.state import runtime_state
from app.services.agent_tools import (
    explain_flow,
    get_incident,
    get_sample_alerts,
    get_sample_flow_context,
    query_flows,
)

DEFAULT_AUDIT_LOG_PATH = BACKEND_ROOT / "data" / "triage_audit.jsonl"
logger = logging.getLogger(__name__)

GUARDRAILS = [
    "No destructive or real host/firewall actions (mock block-rule logged only)",
    "Mandatory human-in-the-loop approval before logging any response",
    "Grounded strictly in verified flow/incident records (returns insufficient data if absent)",
    "Deterministic severity consistency validation against rule/ML label",
]

_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}


class InvestigationNotFoundError(KeyError):
    """Raised when a HITL decision references an unknown investigation_id."""


class InvestigationAlreadyDecidedError(RuntimeError):
    """Raised when a HITL decision is submitted for an already-decided investigation."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_severity(raw: Optional[str]) -> str:
    text = (raw or "").strip().lower()
    if text == "med":
        return "medium"
    if text in _SEVERITY_RANK:
        return text
    return "medium"


def validate_severity(
    proposed_severity: Optional[str],
    label: str,
    confidence: Optional[float] = None,
    flow_count: int = 0,
    distinct_ports: int = 0,
    rule_fired: bool = False,
) -> tuple[str, bool]:
    """Enforce deterministic severity consistency against attack label and incident evidence."""
    lbl = (label or "").strip().lower()
    proposed = _normalize_severity(proposed_severity)
    is_confirmed_or_multi = bool(
        rule_fired or (confidence is not None and confidence >= 0.7) or flow_count >= 2
    )

    if lbl in ("synflood", "udpflood"):
        min_sev = "high" if is_confirmed_or_multi else "medium"
    elif lbl == "scan":
        if rule_fired or distinct_ports >= 50 or flow_count >= 20 or (confidence is not None and confidence >= 0.9):
            min_sev = "high"
        else:
            min_sev = "medium"
    elif lbl in ("bruteforce", "slowloris", "webattack"):
        min_sev = "medium"
    else:
        min_sev = "low"

    final_sev = proposed if _SEVERITY_RANK[proposed] >= _SEVERITY_RANK[min_sev] else min_sev
    return final_sev, True


def _compute_deterministic_severity(
    label: str,
    confidence: Optional[float],
    flow_count: int,
    distinct_ports: int,
    rule_fired: bool,
    has_evidence: bool,
) -> tuple[str, bool]:
    lbl = (label or "").strip().lower()
    if not has_evidence and lbl not in VALID_ATTACK_LABELS:
        return "low", True

    if lbl in ("synflood", "udpflood"):
        raw = "high"
    elif lbl == "scan":
        if rule_fired or distinct_ports >= 50 or flow_count >= 20 or (confidence is not None and confidence >= 0.9):
            raw = "high"
        else:
            raw = "medium"
    elif lbl in ("bruteforce", "slowloris", "webattack"):
        if flow_count >= 10 or (confidence is not None and confidence >= 0.9):
            raw = "high"
        else:
            raw = "medium"
    else:
        raw = "low"

    return validate_severity(
        raw,
        label=lbl,
        confidence=confidence,
        flow_count=flow_count,
        distinct_ports=distinct_ports,
        rule_fired=rule_fired,
    )


def _resolve_llm_runtime() -> tuple[bool, str, str]:
    """Return (llm_enabled, provider_name, api_key) respecting .env and live env overrides."""
    settings = get_settings()
    key_lookup = {
        "gemini": os.getenv("GEMINI_API_KEY", settings.gemini_api_key).strip(),
        "groq": os.getenv("GROQ_API_KEY", settings.groq_api_key).strip(),
        "anthropic": os.getenv("ANTHROPIC_API_KEY", settings.anthropic_api_key).strip(),
        "openai": os.getenv("OPENAI_API_KEY", settings.openai_api_key).strip(),
    }
    requested = os.getenv("CYBERSENTINEL_LLM_PROVIDER", settings.llm_provider).strip().lower()
    if requested in key_lookup:
        if key_lookup[requested]:
            return True, requested, key_lookup[requested]
        return False, "deterministic_fallback", ""

    for provider in ("gemini", "groq", "anthropic", "openai"):
        if key_lookup[provider]:
            return True, provider, key_lookup[provider]
    return False, "deterministic_fallback", ""


def _build_mock_block_rule(attacker_ip: str, has_attack_evidence: bool, reason_tag: str = "INSUFFICIENT DATA") -> str:
    if has_attack_evidence and attacker_ip:
        return f"iptables -A INPUT -s {attacker_ip} -j DROP  # MOCK ONLY (NOT EXECUTED)"
    return (
        f"# NO BLOCK RULE RECOMMENDED — {reason_tag} FOR {attacker_ip or 'UNKNOWN'} "
        "(MOCK ONLY, NOT EXECUTED)"
    )


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("LLM output was not a JSON object")
    return parsed


class AgentService:
    """Orchestrates the 3-tool alert-triage workflow, guardrails, and HITL audit log."""

    def __init__(
        self,
        audit_log_path: Path = DEFAULT_AUDIT_LOG_PATH,
        max_investigations: int = 1000,
    ) -> None:
        self._lock = threading.RLock()
        self.audit_log_path = Path(audit_log_path)
        self.max_investigations = max_investigations
        self._investigations: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._audit_entries: list[AuditLogEntry] = []
        self._audit_loaded_from_disk = False

    def reset_state(self, audit_log_path: Optional[Path] = None) -> None:
        """Reset in-memory investigations and audit entries (primarily for tests)."""
        with self._lock:
            if audit_log_path is not None:
                self.audit_log_path = Path(audit_log_path)
            self._investigations.clear()
            self._audit_entries.clear()
            self._audit_loaded_from_disk = False

    def _ensure_audit_loaded(self) -> None:
        with self._lock:
            if self._audit_loaded_from_disk:
                return
            self._audit_loaded_from_disk = True
            if not self.audit_log_path.is_file():
                return
            loaded: list[AuditLogEntry] = []
            for line in self.audit_log_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    loaded.append(AuditLogEntry(**json.loads(line)))
                except Exception:
                    continue
            self._audit_entries = loaded

    def get_status(self) -> dict[str, Any]:
        llm_enabled, provider, _ = _resolve_llm_runtime()
        return {
            "framework": "custom_tool_loop",
            "llm_enabled": llm_enabled,
            "provider": provider,
            "tools": ["get_incident", "query_flows", "explain_flow"],
            "guardrails": list(GUARDRAILS),
        }

    def get_alerts(self, limit: int = 50) -> dict[str, Any]:
        safe_limit = max(1, min(int(limit), 500))
        recent = runtime_state.get_recent_alerts(limit=safe_limit)
        if recent:
            items = [{**item, "origin": "stream"} for item in recent]
            return {
                "alerts": items,
                "total": len(items),
                "origin": "stream",
            }

        samples = get_sample_alerts(limit=min(safe_limit, 6))
        return {
            "alerts": samples,
            "total": len(samples),
            "origin": "sample",
        }

    def _deterministic_triage(
        self,
        attacker_ip: str,
        resolved_label: str,
        alert_dict: Optional[dict[str, Any]],
        inc_out: dict[str, Any],
        flows_out: dict[str, Any],
        explain_out: dict[str, Any],
    ) -> dict[str, Any]:
        has_tool_evidence = bool(
            inc_out.get("found")
            or flows_out.get("matched", 0) > 0
            or explain_out.get("features_available")
        )
        has_alert_only = (alert_dict is not None) and not has_tool_evidence

        if not has_tool_evidence and not has_alert_only:
            severity, sev_valid = validate_severity("low", "unknown")
            return {
                "label": "unknown",
                "severity": severity,
                "severity_validated": sev_valid,
                "summary": (
                    f"Insufficient data: no incident, flow records, or alert context found for "
                    f"{attacker_ip} in runtime state or the reference dataset."
                ),
                "why_it_fired": (
                    f"Insufficient data: get_incident, query_flows, and explain_flow returned no "
                    f"verified records for {attacker_ip}."
                ),
                "recommended_action": (
                    "Insufficient data to recommend blocking. Verify the source IP or capture "
                    "flow telemetry before taking action."
                ),
                "mock_block_rule": _build_mock_block_rule(attacker_ip, has_attack_evidence=False),
            }

        matched_flows = flows_out.get("flows") or []
        first_flow = matched_flows[0] if matched_flows else {}
        has_attack_flow = any(
            str(f.get("label", "")).strip().lower() in VALID_ATTACK_LABELS
            for f in matched_flows
        )
        is_benign_only = (
            resolved_label == "normal"
            and not inc_out.get("found")
            and not has_alert_only
            and not has_attack_flow
        )
        if is_benign_only:
            matched_n = int(flows_out.get("matched") or inc_out.get("normal_flows_observed") or 0)
            ports_list = flows_out.get("sample_ports") or []
            ports_txt = ", ".join(str(p) for p in ports_list[:5]) if ports_list else "n/a"
            return {
                "label": "normal",
                "severity": "low",
                "severity_validated": True,
                "summary": (
                    f"No attack activity detected for {attacker_ip}; all {matched_n} observed "
                    f"flow(s) are benign normal traffic (sample ports: {ports_txt})."
                ),
                "why_it_fired": (
                    f"get_incident found 0 attack flows for {attacker_ip} and query_flows returned "
                    f"only normal baseline traffic ({explain_out.get('rule_reason') or 'no behaviour rule fired'})."
                ),
                "recommended_action": (
                    f"No block rule recommended. {attacker_ip} shows benign baseline traffic only; "
                    "dismiss if reviewed."
                ),
                "mock_block_rule": _build_mock_block_rule(
                    attacker_ip,
                    has_attack_evidence=False,
                    reason_tag="BENIGN / NORMAL TRAFFIC ONLY",
                ),
            }

        confidence = (alert_dict or {}).get("confidence")
        if confidence is None:
            confidence = first_flow.get("confidence") if first_flow else None
        if confidence is None:
            confidence = explain_out.get("confidence")
        dst_port = (alert_dict or {}).get("dst_port")
        if dst_port is None and first_flow:
            dst_port = first_flow.get("dst_port")
        victim_ip = (alert_dict or {}).get("victim_ip")
        if victim_ip is None and first_flow:
            victim_ip = first_flow.get("dst_ip")

        flow_count = int(inc_out.get("flows") or flows_out.get("matched") or (1 if alert_dict else 0))
        distinct_ports = int(inc_out.get("distinct_ports") or len(flows_out.get("sample_ports") or []))
        victims = int(inc_out.get("victims") or (1 if victim_ip else 0))
        rule_fired = bool(explain_out.get("rule_fired"))

        severity, sev_valid = _compute_deterministic_severity(
            label=resolved_label,
            confidence=float(confidence) if confidence is not None else None,
            flow_count=flow_count,
            distinct_ports=distinct_ports,
            rule_fired=rule_fired,
            has_evidence=has_tool_evidence,
        )

        if has_alert_only:
            conf_txt = f"{float(confidence):.3f}" if confidence is not None else "n/a"
            port_txt = f":{dst_port}" if dst_port is not None else ""
            target_txt = f"{victim_ip}{port_txt}" if victim_ip else f"port {dst_port}"
            return {
                "label": resolved_label,
                "severity": severity,
                "severity_validated": sev_valid,
                "summary": (
                    f"Single submitted {resolved_label} alert for {attacker_ip} -> {target_txt} "
                    f"(confidence {conf_txt}); insufficient data in runtime or reference dataset "
                    "to corroborate multi-flow history."
                ),
                "why_it_fired": (
                    f"Alert reported label='{resolved_label}' with confidence={conf_txt}. "
                    "Insufficient data: no 22-feature vector or stored flow history was available "
                    "for feature-level attribution."
                ),
                "recommended_action": (
                    f"Review {attacker_ip} traffic toward {target_txt} and hold blocking until "
                    "additional flow telemetry confirms persistent activity (HITL approval required)."
                ),
                "mock_block_rule": _build_mock_block_rule(attacker_ip, has_attack_evidence=True),
            }

        # Grounded synthesis from actual tool outputs
        inc_source = inc_out.get("data_source", "dataset_reference")
        sample_ports = flows_out.get("sample_ports") or []
        ports_preview = ", ".join(str(p) for p in sample_ports[:5]) if sample_ports else str(dst_port or "n/a")
        target_clause = f" targeting {victim_ip}" if victim_ip else ""

        if inc_out.get("found"):
            summary = (
                f"Detected {resolved_label} activity from {attacker_ip}{target_clause}: "
                f"{flow_count} attack flow(s) across {distinct_ports} distinct port(s) and "
                f"{victims} victim(s) (source: {inc_source}; sample ports: {ports_preview})."
            )
        else:
            summary = (
                f"Detected {resolved_label} activity from {attacker_ip}{target_clause} across "
                f"{flow_count} matched flow(s) (sample ports: {ports_preview})."
            )

        reasons: list[str] = []
        if explain_out.get("features_available"):
            if rule_fired:
                reasons.append(f"Behaviour rule fired ({explain_out.get('rule_reason')})")
            else:
                reasons.append(str(explain_out.get("rule_reason")))

            top_feats = explain_out.get("top_features") or []
            if top_feats:
                feat_bits = [
                    f"{f['feature']}={f['value']} (normal median={f['normal_median']})"
                    for f in top_feats[:3]
                ]
                reasons.append("Top deviating features: " + "; ".join(feat_bits))
        else:
            reasons.append("No 22-feature vector stored for this flow; grounded in incident/flow summary")

        if confidence is not None:
            ml_lbl = str(explain_out.get("ml_label") or resolved_label).strip().lower()
            if rule_fired and ml_lbl != resolved_label:
                reasons.append(
                    f"XGBoost confidence {float(confidence):.3f} (ml_label={ml_lbl}; overridden to {resolved_label} by behaviour rule)"
                )
            else:
                reasons.append(f"XGBoost confidence {float(confidence):.3f} (label={ml_lbl})")

        why_it_fired = ". ".join(reasons) + "."

        action_by_label = {
            "synflood": (
                f"Stage mock ingress rate-limit / SYN-drop rule for {attacker_ip} on labnet, "
                "verify half-open connection queue on target, and require human approval before logging."
            ),
            "udpflood": (
                f"Stage mock ingress UDP rate-limit / drop rule for {attacker_ip}, inspect "
                f"targeted UDP ports ({ports_preview}), and require human approval before logging."
            ),
            "scan": (
                f"Stage mock block/rate-limit rule for {attacker_ip} after port-sweep across "
                f"{distinct_ports} port(s) (sample: {ports_preview}) and inspect exposed services."
            ),
            "bruteforce": (
                f"Inspect authentication logs on {victim_ip or 'victim host'} port {dst_port or 22}, "
                f"stage mock drop rule for {attacker_ip}, and confirm account lockout policies."
            ),
            "slowloris": (
                f"Inspect HTTP connection-timeout / keepalive limits on {victim_ip or 'web server'} "
                f"port {dst_port or 80} and stage mock block rule for {attacker_ip}."
            ),
            "webattack": (
                f"Inspect HTTP access/payload logs on {victim_ip or 'web server'} port {dst_port or 80} "
                f"for requests from {attacker_ip} and stage mock drop rule pending review."
            ),
        }
        recommended_action = action_by_label.get(
            resolved_label,
            f"Inspect telemetry for {attacker_ip} and stage mock review rule pending human decision.",
        )

        return {
            "label": resolved_label,
            "severity": severity,
            "severity_validated": sev_valid,
            "summary": summary,
            "why_it_fired": why_it_fired,
            "recommended_action": recommended_action,
            "mock_block_rule": _build_mock_block_rule(attacker_ip, has_attack_evidence=True),
        }

    async def _synthesize_with_llm(
        self,
        provider: str,
        api_key: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        system_prompt = (
            "You are CyberSentinel AI's SOC triage assistant. "
            "Use ONLY the numbers, IPs, ports, and feature values provided in the JSON tool output. "
            "Never invent IPs, ports, flow counts, or feature values. Never propose destructive live "
            "execution; actions are recommendations only. "
            "Respond strictly as a JSON object with keys: "
            "severity (one of low, medium, high), summary, why_it_fired, recommended_action."
        )
        user_prompt = json.dumps(payload, separators=(",", ":"))

        async with httpx.AsyncClient(timeout=12.0) as client:
            if provider == "openai":
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
            elif provider == "groq":
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": "llama-3.1-8b-instant",
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
            elif provider == "anthropic":
                resp = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": "claude-3-5-haiku-latest",
                        "max_tokens": 500,
                        "temperature": 0.1,
                        "system": system_prompt,
                        "messages": [{"role": "user", "content": user_prompt}],
                    },
                )
                resp.raise_for_status()
                content_blocks = resp.json().get("content", [])
                text = "".join(b.get("text", "") for b in content_blocks if isinstance(b, dict))
            elif provider == "gemini":
                resp = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}",
                    json={
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"parts": [{"text": user_prompt}]}],
                        "generationConfig": {
                            "temperature": 0.1,
                            "responseMimeType": "application/json",
                        },
                    },
                )
                resp.raise_for_status()
                candidates = resp.json().get("candidates", [])
                parts = candidates[0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            else:
                raise ValueError(f"Unsupported LLM provider: {provider}")

        parsed = _extract_json_object(text)
        for required_key in ("severity", "summary", "why_it_fired", "recommended_action"):
            if not str(parsed.get(required_key, "")).strip():
                raise ValueError(f"LLM response missing non-empty field: {required_key}")
        return parsed

    async def investigate(self, req: InvestigateRequest) -> InvestigateResponse:
        if not req.flow_id and not req.attacker_ip and req.alert is None:
            raise ValueError("Provide at least one of flow_id, attacker_ip, or alert.")

        ctx: Optional[dict[str, Any]] = None
        if req.flow_id:
            ctx = runtime_state.get_flow_context(req.flow_id) or get_sample_flow_context(req.flow_id)

        source_domain: Optional[str] = None
        if ctx and ctx.get("source") == "simulation":
            source_domain = "simulation"
        elif ctx and ctx.get("source") in ("simulated_live", "live_vm"):
            source_domain = "live"
        elif req.flow_id:
            if req.flow_id.startswith("sim-"):
                source_domain = "simulation"
            elif req.flow_id.startswith(("simlive-", "vm-")):
                source_domain = "live"

        alert_dict: Optional[dict[str, Any]] = (
            req.alert.model_dump() if req.alert is not None else (dict(ctx["alert"]) if ctx and ctx.get("alert") else None)
        )
        attacker_ip = (req.attacker_ip or (alert_dict or {}).get("attacker_ip") or "").strip()
        if not attacker_ip:
            raise ValueError("Could not resolve attacker_ip from request or flow_id.")

        # Step 1: get_incident(attacker_ip)
        inc_out = get_incident(attacker_ip, source_domain=source_domain)

        # Step 2: query_flows(...)
        label_hint = (alert_dict or {}).get("label")
        flows_in: dict[str, Any] = {"src_ip": attacker_ip, "limit": 5}
        if label_hint:
            flows_in["label"] = label_hint
        flows_out = query_flows(**flows_in, source_domain=source_domain)
        if flows_out.get("matched", 0) == 0 and label_hint:
            # Retry without label filter so other runtime/dataset flows for this IP are not missed.
            flows_in = {"src_ip": attacker_ip, "limit": 5}
            flows_out = query_flows(**flows_in, source_domain=source_domain)

        # If alert_dict was missing, attempt to enrich from first matched flow.
        matched_flows = flows_out.get("flows") or []
        effective_flow_id = req.flow_id or (matched_flows[0].get("flow_id") if matched_flows else None)

        # Step 3: explain_flow(...)
        explain_out = explain_flow(
            flow_id=effective_flow_id,
            alert=alert_dict,
            flow_features=(ctx or {}).get("features"),
        )
        explain_in = {
            "flow_id": effective_flow_id,
            "attacker_ip": attacker_ip,
        }

        tool_trace = [
            {"tool": "get_incident", "input": {"attacker_ip": attacker_ip}, "output": inc_out},
            {"tool": "query_flows", "input": flows_in, "output": flows_out},
            {"tool": "explain_flow", "input": explain_in, "output": explain_out},
        ]

        resolved_label = str(
            (alert_dict or {}).get("label")
            or explain_out.get("ml_label")
            or (matched_flows[0].get("label") if matched_flows else "")
            or (inc_out.get("attacks", "").split(",")[0] if inc_out.get("attacks") else "")
            or "unknown"
        ).strip().lower()

        deterministic = self._deterministic_triage(
            attacker_ip=attacker_ip,
            resolved_label=resolved_label,
            alert_dict=alert_dict,
            inc_out=inc_out,
            flows_out=flows_out,
            explain_out=explain_out,
        )

        provider_used = "deterministic_fallback"
        summary = deterministic["summary"]
        why_it_fired = deterministic["why_it_fired"]
        recommended_action = deterministic["recommended_action"]
        severity = deterministic["severity"]
        severity_validated = deterministic["severity_validated"]
        mock_block_rule = deterministic["mock_block_rule"]

        has_tool_evidence = bool(
            inc_out.get("found")
            or flows_out.get("matched", 0) > 0
            or explain_out.get("features_available")
        )

        llm_enabled, llm_provider, api_key = _resolve_llm_runtime()
        if llm_enabled and has_tool_evidence and deterministic["label"] in VALID_ATTACK_LABELS:
            try:
                llm_payload = {
                    "attacker_ip": attacker_ip,
                    "label": resolved_label,
                    "alert": alert_dict,
                    "incident": inc_out,
                    "flows": flows_out,
                    "explanation": explain_out,
                }
                llm_out = await self._synthesize_with_llm(llm_provider, api_key, llm_payload)
                confidence = (alert_dict or {}).get("confidence") or explain_out.get("confidence")
                flow_count = int(inc_out.get("flows") or flows_out.get("matched") or 0)
                distinct_ports = int(inc_out.get("distinct_ports") or len(flows_out.get("sample_ports") or []))
                severity, severity_validated = validate_severity(
                    str(llm_out.get("severity")),
                    label=resolved_label,
                    confidence=float(confidence) if confidence is not None else None,
                    flow_count=flow_count,
                    distinct_ports=distinct_ports,
                    rule_fired=bool(explain_out.get("rule_fired")),
                )
                summary = str(llm_out["summary"]).strip()
                why_it_fired = str(llm_out["why_it_fired"]).strip()
                recommended_action = str(llm_out["recommended_action"]).strip()
                provider_used = llm_provider
            except Exception as exc:
                logger.warning(
                    "LLM triage synthesis failed for provider=%s (%s); using deterministic_fallback.",
                    llm_provider,
                    exc,
                )
                provider_used = "deterministic_fallback"

        inv_id = f"inv-{uuid4().hex[:8]}"
        response = InvestigateResponse(
            investigation_id=inv_id,
            created_at=_utc_now_iso(),
            attacker_ip=attacker_ip,
            label=deterministic["label"],
            severity=severity,
            severity_validated=severity_validated,
            provider_used=provider_used,
            summary=summary,
            why_it_fired=why_it_fired,
            recommended_action=recommended_action,
            mock_block_rule=mock_block_rule,
            tool_trace=tool_trace,
            status="pending_approval",
        )

        with self._lock:
            self._investigations[inv_id] = response.model_dump()
            self._investigations.move_to_end(inv_id)
            while len(self._investigations) > self.max_investigations:
                self._investigations.popitem(last=False)

        return response

    def record_decision(self, req: DecisionRequest) -> AuditLogEntry:
        analyst = req.analyst.strip()
        if not analyst:
            raise ValueError("analyst name must not be empty")

        self._ensure_audit_loaded()
        with self._lock:
            inv = self._investigations.get(req.investigation_id)
            if inv is None:
                raise InvestigationNotFoundError(
                    f"Investigation not found: {req.investigation_id}"
                )
            if inv.get("status") in {"approved", "dismissed"}:
                raise InvestigationAlreadyDecidedError(
                    f"Investigation {req.investigation_id} already decided ({inv['status']})."
                )

            entry = AuditLogEntry(
                audit_id=f"aud-{uuid4().hex[:8]}",
                investigation_id=req.investigation_id,
                timestamp=_utc_now_iso(),
                decision=req.decision,
                analyst=analyst,
                note=(req.note or "").strip(),
                attacker_ip=inv["attacker_ip"],
                label=inv["label"],
                severity=inv["severity"],
                mock_block_rule=inv["mock_block_rule"],
                executed=False,
            )

            inv["status"] = "approved" if req.decision == "approve" else "dismissed"
            self._audit_entries.append(entry)

            self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_log_path.open("a", encoding="utf-8") as fh:
                fh.write(entry.model_dump_json() + "\n")

            return entry

    def get_audit_log(self, limit: int = 100) -> dict[str, Any]:
        self._ensure_audit_loaded()
        safe_limit = max(1, min(int(limit), 500))
        with self._lock:
            entries = [e.model_dump() for e in reversed(self._audit_entries)]
            return {
                "entries": entries[:safe_limit],
                "total": len(self._audit_entries),
            }


agent_service = AgentService()

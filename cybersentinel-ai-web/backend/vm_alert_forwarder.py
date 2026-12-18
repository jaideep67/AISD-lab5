"""Lightweight stdlib-only Mint VM -> Bridge POST alert forwarder.

Runs inside ~/nids-env (or any Python 3.9+ env) with zero third-party dependencies.
Supports:
  --mode tail --alerts-csv results/alerts.csv
  --mode stdin  (pipes stdout lines formatted by detect_core.alert_text)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Optional

ALERT_LINE_RE = re.compile(
    r"^(\d{2}:\d{2}:\d{2})\s+\[ALERT\]\s+([A-Za-z0-9_]+)\s+from\s+"
    r"(\S+)\s+->\s+(\S+):(\d+)\s+\|\s+conf\s+([0-9.]+)\s+\|\s+"
    r"predict\s+([0-9.]+)ms\s+\|\s+delay\s+([0-9.]+)s"
)

VALID_ATTACK_LABELS = frozenset(
    {"bruteforce", "scan", "slowloris", "synflood", "udpflood", "webattack"}
)


def _normalize_alert(raw: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Validate and coerce a raw dict into the strict 8-key canonical alert."""
    label = str(raw.get("label", "")).strip().lower()
    if not label or label == "normal" or label not in VALID_ATTACK_LABELS:
        return None
    try:
        return {
            "time": str(raw["time"]).strip(),
            "attacker_ip": str(raw["attacker_ip"]).strip(),
            "victim_ip": str(raw["victim_ip"]).strip(),
            "dst_port": int(raw["dst_port"]),
            "label": label,
            "confidence": round(float(raw["confidence"]), 3),
            "predict_ms": round(float(raw["predict_ms"]), 3),
            "delay_s": round(float(raw["delay_s"]), 2),
        }
    except (KeyError, TypeError, ValueError):
        return None


def parse_alert_line(line: str) -> Optional[dict[str, Any]]:
    """Parse a single line formatted by detect_core.alert_text()."""
    m = ALERT_LINE_RE.match(line.strip())
    if not m:
        return None
    t_str, label, src_ip, dst_ip, port, conf, p_ms, d_s = m.groups()
    return _normalize_alert(
        {
            "time": t_str,
            "attacker_ip": src_ip,
            "victim_ip": dst_ip,
            "dst_port": port,
            "label": label,
            "confidence": conf,
            "predict_ms": p_ms,
            "delay_s": d_s,
        }
    )


def parse_csv_row(row: dict[str, str]) -> Optional[dict[str, Any]]:
    """Parse a DictReader row from detect_v2.py's results/alerts.csv."""
    return _normalize_alert(row)


def post_batch(
    bridge_url: str,
    interface: str,
    alerts: list[dict[str, Any]],
    total_flows_seen: Optional[int] = None,
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    """POST a batch of alerts to /api/live/ingest using urllib.request."""
    payload: dict[str, Any] = {
        "interface": interface,
        "alerts": alerts,
    }
    if total_flows_seen is not None:
        payload["total_flows_seen"] = int(total_flows_seen)

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        bridge_url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else {"accepted": len(alerts)}


def _flush_batch(
    batch: list[dict[str, Any]],
    bridge_url: str,
    interface: str,
    total_flows_seen: Optional[int] = None,
) -> bool:
    if not batch:
        return True
    try:
        res = post_batch(bridge_url, interface, batch, total_flows_seen=total_flows_seen)
        print(
            f"[forwarder] sent {len(batch)} alert(s) -> accepted={res.get('accepted', len(batch))} "
            f"total_alerts={res.get('total_alerts', '?')}",
            flush=True,
        )
        return True
    except urllib.error.HTTPError as exc:
        print(f"[forwarder] HTTP {exc.code}: {exc.reason}", file=sys.stderr, flush=True)
    except urllib.error.URLError as exc:
        print(f"[forwarder] connection error: {exc.reason}", file=sys.stderr, flush=True)
    except Exception as exc:
        print(f"[forwarder] send failed: {exc}", file=sys.stderr, flush=True)
    return False


def run_tail_mode(
    alerts_csv: str,
    bridge_url: str,
    interface: str,
    batch_ms: int,
    from_start: bool = False,
    poll_s: float = 0.05,
) -> None:
    """Tail results/alerts.csv written by detect_v2.py and forward new rows in batches."""
    batch_s = max(0.05, batch_ms / 1000.0)
    header: Optional[list[str]] = None
    offset = 0
    partial = ""
    pending: list[dict[str, Any]] = []
    last_flush = time.monotonic()

    if os.path.exists(alerts_csv) and not from_start:
        with open(alerts_csv, "r", encoding="utf-8", errors="replace") as fh:
            first_line = fh.readline()
            if first_line:
                header = next(csv.reader([first_line]))
            fh.seek(0, os.SEEK_END)
            offset = fh.tell()

    print(
        f"[forwarder] tailing {alerts_csv} -> {bridge_url} (iface={interface}, batch={batch_ms}ms)",
        flush=True,
    )

    try:
        while True:
            if os.path.exists(alerts_csv):
                size = os.path.getsize(alerts_csv)
                if size < offset:
                    # detect_v2.py restarted and overwrote alerts.csv
                    offset = 0
                    header = None
                    partial = ""

                if size > offset:
                    with open(alerts_csv, "r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                        offset = fh.tell()

                    data = partial + chunk
                    lines = data.splitlines(keepends=True)
                    partial = ""
                    if lines and not lines[-1].endswith(("\n", "\r")):
                        partial = lines.pop()

                    for raw_line in lines:
                        stripped = raw_line.strip()
                        if not stripped:
                            continue
                        row_vals = next(csv.reader([stripped]))
                        if header is None or row_vals == [
                            "time",
                            "attacker_ip",
                            "victim_ip",
                            "dst_port",
                            "label",
                            "confidence",
                            "predict_ms",
                            "delay_s",
                        ]:
                            header = row_vals
                            continue
                        if len(row_vals) != len(header):
                            continue
                        alert = parse_csv_row(dict(zip(header, row_vals)))
                        if alert is not None:
                            pending.append(alert)

            now = time.monotonic()
            if pending and (now - last_flush >= batch_s):
                if _flush_batch(pending, bridge_url, interface):
                    pending.clear()
                elif len(pending) > 10000:
                    pending = pending[-10000:]
                last_flush = now

            time.sleep(poll_s)
    except KeyboardInterrupt:
        if pending:
            _flush_batch(pending, bridge_url, interface)
        print("\n[forwarder] stopped.", flush=True)


def run_stdin_mode(
    bridge_url: str,
    interface: str,
    batch_ms: int,
    stream: Any = None,
) -> None:
    """Read detect_v2.py stdout lines from stdin and forward parsed [ALERT] lines."""
    stream = stream or sys.stdin
    batch_s = max(0.05, batch_ms / 1000.0)
    pending: list[dict[str, Any]] = []
    last_flush = time.monotonic()

    print(
        f"[forwarder] reading stdin -> {bridge_url} (iface={interface}, batch={batch_ms}ms)",
        flush=True,
    )

    try:
        for line in stream:
            alert = parse_alert_line(line)
            if alert is not None:
                pending.append(alert)
            now = time.monotonic()
            if pending and (now - last_flush >= batch_s):
                if _flush_batch(pending, bridge_url, interface):
                    pending.clear()
                elif len(pending) > 10000:
                    pending = pending[-10000:]
                last_flush = now
        if pending:
            _flush_batch(pending, bridge_url, interface)
    except KeyboardInterrupt:
        if pending:
            _flush_batch(pending, bridge_url, interface)
        print("\n[forwarder] stopped.", flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CyberSentinel AI Mint VM -> Backend Bridge alert forwarder (stdlib-only)."
    )
    parser.add_argument(
        "--mode",
        choices=("tail", "stdin"),
        default="tail",
        help="Input mode: tail alerts.csv or parse [ALERT] lines from stdin.",
    )
    parser.add_argument(
        "--alerts-csv",
        default="results/alerts.csv",
        help="Path to alerts.csv when using --mode tail.",
    )
    parser.add_argument(
        "--bridge-url",
        default="http://127.0.0.1:8000/api/live/ingest",
        help="Target FastAPI bridge ingest endpoint.",
    )
    parser.add_argument(
        "--interface",
        default="enp0s8",
        help="Network interface label reported to the bridge (e.g. enp0s8 or enp0s3).",
    )
    parser.add_argument(
        "--batch-ms",
        type=int,
        default=250,
        help="Batch flush interval in milliseconds.",
    )
    parser.add_argument(
        "--from-start",
        action="store_true",
        help="In tail mode, read existing rows from the beginning of alerts.csv.",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.mode == "tail":
        run_tail_mode(
            alerts_csv=args.alerts_csv,
            bridge_url=args.bridge_url,
            interface=args.interface,
            batch_ms=args.batch_ms,
            from_start=args.from_start,
        )
    else:
        run_stdin_mode(
            bridge_url=args.bridge_url,
            interface=args.interface,
            batch_ms=args.batch_ms,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

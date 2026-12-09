"""Authorized, bounded asset inventory for JARVIS Cyber Intelligence.

TCP connect checks only. No exploit payloads, credential attacks, stealth,
persistence or target modification. Every target must match explicit scope.
"""
from __future__ import annotations
import ipaddress
import json
import os
import socket
import time
from typing import Any

DEFAULT_PORTS = (22, 53, 80, 443, 445, 3389, 5432, 8000, 8080, 8443)
MAX_PORTS = 12
CONNECT_TIMEOUT = 0.7
MAX_ASSESS_SECONDS = 30

class ScopeError(ValueError):
    pass

def _configured_scope(namespace: dict) -> list[str]:
    cfg = namespace.get("CONFIG") or {}
    raw = os.environ.get("JARVIS_CYBER_ALLOWED_TARGETS") or cfg.get("cyber_allowed_targets") or []
    if isinstance(raw, str):
        try: raw = json.loads(raw)
        except json.JSONDecodeError as exc: raise ScopeError("JARVIS_CYBER_ALLOWED_TARGETS must be a JSON array.") from exc
    if not isinstance(raw, list):
        raise ScopeError("Cyber scope must be a list of IPs, CIDRs or exact hostnames.")
    return [str(x).strip().lower() for x in raw if str(x).strip()][:128]

def _host_allowed(host: str, scope: list[str]) -> bool:
    normalized = host.strip().rstrip(".").lower()
    try: address = ipaddress.ip_address(normalized)
    except ValueError: address = None
    for entry in scope:
        try:
            network = ipaddress.ip_network(entry, strict=False)
            if address is not None and address in network: return True
        except ValueError:
            if address is None and normalized == entry.rstrip("."): return True
    return False

def _resolve(host: str) -> list[str]:
    try:
        records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ScopeError("Target could not be resolved.") from exc
    addresses = sorted({str(ipaddress.ip_address(r[4][0].split("%", 1)[0])) for r in records})
    if not addresses: raise ScopeError("Target resolved to no addresses.")
    return addresses

def assess_target(host: str, ports: list[int], scope: list[str]) -> dict:
    host = str(host or "").strip()
    if not host or len(host) > 253 or any(ch in host for ch in "/@?#"):
        raise ScopeError("Provide a hostname or IP address, not a URL.")
    if not _host_allowed(host, scope):
        raise ScopeError("Target is outside the configured authorized scope.")
    if not isinstance(ports, list) or not ports or len(ports) > MAX_PORTS:
        raise ScopeError(f"Choose between 1 and {MAX_PORTS} ports.")
    normalized = []
    for value in ports:
        if type(value) is not int: raise ScopeError("Ports must be JSON integers.")
        port = value
        if port < 1 or port > 65535 or port in normalized: raise ScopeError("Ports must be unique integers from 1 to 65535.")
        normalized.append(port)
    addresses = _resolve(host)
    findings, started = [], time.monotonic()
    for address in addresses[:4]:
        for port in normalized:
            if time.monotonic() - started > MAX_ASSESS_SECONDS:
                raise ScopeError("Assessment time budget exceeded.")
            family = socket.AF_INET6 if ":" in address else socket.AF_INET
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(CONNECT_TIMEOUT)
            try:
                if sock.connect_ex((address, port)) == 0:
                    findings.append({"address": address, "port": port, "state": "open"})
            finally:
                sock.close()
    return {"target": host, "resolved_addresses": addresses[:4], "ports_checked": normalized,
            "open_services": findings, "method": "bounded_tcp_connect_inventory",
            "limitations": ["No service fingerprinting or exploit validation was performed.",
                            "An open TCP port is not proof of a vulnerability."],
            "duration_seconds": round(time.monotonic() - started, 3)}

def install(namespace: dict[str, Any]) -> None:
    app = namespace["app"]
    from fastapi import HTTPException, Request
    def local_only(request: Request):
        try:
            peer = ipaddress.ip_address(request.client.host if request.client else "")
            if not peer.is_loopback: raise HTTPException(status_code=403, detail="Cyber operator API is local-only.")
        except ValueError:
            raise HTTPException(status_code=403, detail="Cyber operator API is local-only.")
    def scope():
        try: return _configured_scope(namespace)
        except ScopeError as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    register_tool = namespace.get("tool")
    if callable(register_tool):
        @register_tool("cyber_asset_inventory", "Perform a bounded TCP service inventory against an explicitly allowlisted asset. JARVIS must obtain user confirmation before running this network assessment.",
                       {"target": {"type": "string", "description": "Exact authorized hostname or IP"}, "ports": {"type": "array", "items": {"type": "integer"}, "description": "Up to 12 TCP ports; defaults to a conservative common-port set"}}, ["target"])
        def _cyber_asset_inventory(target: str, ports: list[int] | None = None):
            allowed = _configured_scope(namespace)
            if not allowed: return "Cyber scope is empty. Configure authorized targets first."
            result = assess_target(target, ports if ports is not None else list(DEFAULT_PORTS), allowed)
            runtime = namespace.get("_AUTONOMY_RUNTIME")
            if runtime is not None:
                runtime.store.audit("cyber_asset_assessment", {
                    "target": result["target"], "resolved_addresses": result["resolved_addresses"],
                    "ports_checked": result["ports_checked"], "open_services": result["open_services"],
                    "method": result["method"],
                })
            return result

    @app.get("/cyber/status")
    async def cyber_status(request: Request):
        local_only(request)
        allowed = scope()
        return {"available": True, "mode": "authorized_scope_only", "configured_scope_entries": len(allowed),
                "scope_configured": bool(allowed),
                "capabilities": ["asset_scope_validation", "bounded_tcp_connect_inventory", "structured_findings"],
                "not_enabled": ["exploitation", "credential_attacks", "stealth", "persistence", "evasion"]}

    @app.get("/cyber/scope")
    async def cyber_scope(request: Request):
        local_only(request)
        return {"targets": scope()}

    @app.post("/cyber/assess")
    async def cyber_assess(payload: dict, request: Request):
        local_only(request)
        allowed = scope()
        if not allowed:
            raise HTTPException(status_code=409, detail="Configure JARVIS_CYBER_ALLOWED_TARGETS before assessing assets.")
        target, ports = payload.get("target"), payload.get("ports", list(DEFAULT_PORTS))
        if not isinstance(target, str) or not isinstance(ports, list):
            raise HTTPException(status_code=422, detail="target must be a hostname/IP and ports must be an array.")
        try:
            result = assess_target(target, ports, allowed)
            runtime = namespace.get("_AUTONOMY_RUNTIME")
            if runtime is not None:
                runtime.store.audit("cyber_asset_assessment", {
                    "target": result["target"], "resolved_addresses": result["resolved_addresses"],
                    "ports_checked": result["ports_checked"], "open_services": result["open_services"],
                    "method": result["method"],
                })
            return result
        except (ScopeError, ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

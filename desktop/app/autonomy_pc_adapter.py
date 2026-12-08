"""Local operator API adapter for JARVIS's existing guarded PC-control tool.

This intentionally delegates to pc_control.use_computer instead of duplicating
PyAutoGUI logic. The existing per-step risky-action confirmation, stop flag,
failsafe, step/time caps and visual re-check loop remain authoritative.
"""
from __future__ import annotations

from typing import Any


def install(namespace: dict[str, Any]) -> None:
    app = namespace["app"]
    registry = namespace.get("_TOOL_REGISTRY", {})
    pc_state = namespace.get("_PC_CONTROL_RUN")
    runtime = namespace.get("_AUTONOMY_RUNTIME")

    def ensure_enabled():
        if runtime is None or not runtime.enabled:
            raise HTTPException(status_code=409, detail="Autonomy is disabled. Set JARVIS_AUTONOMY_ENABLED=1 and restart JARVIS.")
        if runtime.paused:
            raise HTTPException(status_code=409, detail="Autonomy is paused.")

    def tool():
        fn = registry.get("use_computer")
        if not callable(fn) or pc_state is None:
            raise RuntimeError("PC control is not available in this JARVIS installation.")
        return fn

    from fastapi import HTTPException
    from fastapi.responses import HTMLResponse

    @app.get("/autonomy/pc/status")
    async def autonomy_pc_status():
        if pc_state is None:
            raise HTTPException(status_code=503, detail="PC control is not available.")
        return {
            "available": callable(registry.get("use_computer")),
            "busy": bool(pc_state.get("busy")),
            "task": str(pc_state.get("task") or ""),
            "stop_requested": bool(pc_state.get("stop")),
            "steps": int(pc_state.get("steps") or 0),
            "pending_approval": bool(pc_state.get("pending")),
            "pending_action": ({
                key: (pc_state.get("pending") or {}).get(key)
                for key in ("action", "element", "text", "keys", "amount", "risky")
                if key in (pc_state.get("pending") or {})
            } if pc_state.get("pending") else None),
            "log": list(pc_state.get("log") or [])[-12:],
        }

    @app.post("/autonomy/pc/start")
    async def autonomy_pc_start(payload: dict):
        task = str(payload.get("task") or "").strip()
        ensure_enabled()
        if not task or len(task) > 1200:
            raise HTTPException(status_code=422, detail="Provide a PC task between 1 and 1200 characters.")
        if pc_state is None:
            raise HTTPException(status_code=503, detail="PC control is not available.")
        if pc_state.get("busy"):
            raise HTTPException(status_code=409, detail="A PC task is already running.")
        # Never accept a caller-supplied confirmed=true on task start. Risky
        # actions must stop at pc_control's existing in-conversation approval.
        try:
            result = tool()(task=task, action="start", confirmed=False)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"accepted": True, "message": str(result), "status": "starting"}

    @app.post("/autonomy/pc/stop")
    async def autonomy_pc_stop():
        try:
            result = tool()(action="stop")
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"accepted": True, "message": str(result)}

    @app.post("/autonomy/pc/continue")
    async def autonomy_pc_continue(payload: dict):
        ensure_enabled()
        if payload.get("confirmed") is not True:
            raise HTTPException(status_code=400, detail="Explicit confirmed=true is required after reviewing the pending action.")
        if pc_state is None or not pc_state.get("pending"):
            raise HTTPException(status_code=409, detail="There is no pending PC action to approve.")
        try:
            result = tool()(action="continue", confirmed=True)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"accepted": True, "message": str(result), "scope": "one risky step only"}

    @app.get("/autonomy/dashboard", response_class=HTMLResponse)
    async def autonomy_dashboard():
        return HTMLResponse(_DASHBOARD)


_DASHBOARD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JARVIS Autonomy</title><style>
:root{color-scheme:dark;font:15px system-ui;background:#090d13;color:#e8eef7}body{max-width:900px;margin:32px auto;padding:0 18px}
h1{letter-spacing:.08em}section{background:#121a25;border:1px solid #26364a;border-radius:14px;padding:18px;margin:14px 0}
button,input,textarea{font:inherit;border-radius:9px;border:1px solid #34485e;background:#0b111a;color:inherit;padding:10px}
button{cursor:pointer;margin:5px 5px 5px 0}button.primary{background:#bd9148;color:#111;border:0}
textarea{width:100%;min-height:76px;box-sizing:border-box}pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#b9c9dc}
small,.muted{color:#94a7bd}.status{font-weight:650}#error{color:#ff9d9d}
</style></head><body><h1>JARVIS / AUTONOMY</h1>
<p class="muted">Local operator console. Model proposals are not permissions; PC actions still use the existing confirmation and stop controls.</p>
<section><h2>Runtime</h2><div id="runtime" class="status">Loading…</div><button onclick="refresh()">Refresh</button>
<button onclick="pause(true)">Pause</button><button onclick="pause(false)">Resume</button></section>
<section><h2>Plan a research task</h2><textarea id="goal" placeholder="Research current options for…"></textarea><p><button class="primary" onclick="plan()">Generate plan and queue</button></p><pre id="planresult"></pre></section>
<section><h2>Workspace coding task</h2><textarea id="workspacegoal" placeholder="Describe the code change or project task. Workspace must be configured in JARVIS settings."></textarea><p><button class="primary" onclick="workspacePlan()">Plan and queue workspace task</button></p><pre id="workspaceresult"></pre></section>
<section><h2>Approval inbox</h2><div id="approvals">No pending approvals.</div></section>
<section><h2>PC control</h2><textarea id="pctask" placeholder="Describe the task to perform on this PC…"></textarea><p><button class="primary" onclick="pcstart()">Start PC task</button><button onclick="pcstop()">Stop</button><button onclick="pcapprove()">Approve one pending risky step</button></p><div id="pcstatus" class="status">Loading…</div><pre id="pclog"></pre></section>
<section><h2>Recent runs</h2><pre id="runs">Loading…</pre></section><p id="error"></p>
<script>
async function api(path,body){const r=await fetch(path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);return d}
async function refresh(){try{const [s,r,p,a]=await Promise.all([api('/autonomy/status'),api('/autonomy/runs'),api('/autonomy/pc/status').catch(e=>({available:false,error:e.message})),api('/autonomy/approvals')]);document.querySelector('#runtime').textContent=JSON.stringify(s,null,2);document.querySelector('#runs').textContent=JSON.stringify(r.runs,null,2);document.querySelector('#pcstatus').textContent=JSON.stringify(p,null,2);document.querySelector('#pclog').textContent=(p.log||[]).join('\\n');const box=document.querySelector('#approvals');box.replaceChildren();for(const item of (a.approvals||[])){const article=document.createElement('article');const heading=document.createElement('b');heading.textContent=item.action+' — '+item.goal;const details=document.createElement('pre');details.textContent=JSON.stringify(item.arguments,null,2);article.append(heading,details);for(const [label,value] of [['Approve once',true],['Deny',false]]){const button=document.createElement('button');button.textContent=label;button.onclick=()=>resolveApproval(item.approval_id,value);article.append(button)}box.append(article)}if(!box.childNodes.length)box.textContent='No pending approvals.';document.querySelector('#error').textContent=''}catch(e){document.querySelector('#error').textContent=e.message}}
async function pause(v){try{await api('/autonomy/pause',{paused:v});await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
async function plan(){try{const d=await api('/autonomy/plan',{goal:document.querySelector('#goal').value});document.querySelector('#planresult').textContent=JSON.stringify(d,null,2);await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
async function workspacePlan(){try{const d=await api('/autonomy/workspace/plan',{goal:document.querySelector('#workspacegoal').value});document.querySelector('#workspaceresult').textContent=JSON.stringify(d,null,2);await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
async function resolveApproval(id,approved){try{await api('/autonomy/approvals/'+id+'/resolve',{approved});await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
async function pcstart(){try{const d=await api('/autonomy/pc/start',{task:document.querySelector('#pctask').value});document.querySelector('#pclog').textContent=JSON.stringify(d,null,2);await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
async function pcstop(){try{await api('/autonomy/pc/stop',{});await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
async function pcapprove(){try{await api('/autonomy/pc/continue',{confirmed:true});await refresh()}catch(e){document.querySelector('#error').textContent=e.message}}
refresh();setInterval(refresh,3000);
</script></body></html>"""

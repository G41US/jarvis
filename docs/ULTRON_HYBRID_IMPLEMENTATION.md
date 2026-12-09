# JARVIS Ultron-Inspired Hybrid Architecture

Status: implementation foundation on feature/ultron-hybrid-intelligence-cyber.
This document is a staged engineering plan, not a claim that every capability is complete.

## Decisions
- Intelligence: hybrid cloud and local model routing.
- Autonomy: high within explicitly configured scopes and budgets.
- Cybersecurity: authorized defensive research and assessment.
- Deployment: Windows desktop, Android and approved cloud services.

## Existing foundation retained
This branch extends the durable autonomy runtime, SQLite task store, model
router, deterministic governor, workspace executor, approval inbox, safe
fetcher and guarded PC-control adapter. Existing conversation, voice, wake
word, visual face, memory, proactive routines and Android workflows remain on
their existing code paths.

## Multi-agent planning
autonomy_agents.py adds planner, researcher, engineer, security analyst and
independent reviewer roles. Specialists use the existing model router and
produce bounded proposals only. They have no tool handles and cannot execute.
The existing AutonomyRuntime and AutonomyGovernor remain the only execution
path.

Endpoints:
- GET /autonomy/agents/status
- POST /autonomy/agents/plan

## Cyber Intelligence foundation
cyber_intel.py adds explicit target allowlisting using exact IPs, CIDRs or exact
hostnames. Its first assessment primitive is bounded TCP connect inventory.
It does not exploit, brute-force, persist, evade or modify targets. Findings
are written to the autonomy audit log.

Configure in config.json:
{
  "cyber_allowed_targets": ["192.168.1.10", "192.168.1.0/24", "lab.example.test"]
}
Or set JARVIS_CYBER_ALLOWED_TARGETS to a JSON array. Only configure systems
and networks for which you have authorization.

Endpoints:
- GET /cyber/status
- GET /cyber/scope
- POST /cyber/assess

The API is loopback-only; keep the desktop server bound to 127.0.0.1. An open
TCP port is not proof of a vulnerability. This module is an inventory
foundation, not a complete penetration-testing suite.

## Remaining roadmap
1. Run existing and new tests on Python 3.11, 3.12 and 3.13.
2. Harden cloud proxy rate limiting and disable WebView debugging in release
   builds; review the existing security PR before carrying changes over.
3. Complete phone-to-PC handoff after verifying the PC-side companion.
4. Add model health/latency telemetry and task-specific privacy routing.
5. Connect agent proposals to durable task plans with approval summaries;
   keep the governor as the sole side-effect boundary.
6. Expand cyber analysis with safe service identification, advisory
   correlation, authenticated configuration checks, log analysis, evidence
   collection and remediation plans for explicitly scoped assets.
7. Add isolated malware analysis with disposable snapshots and resource quotas.
8. Add multi-device task synchronization, offline queueing and reconnect
   recovery; never expose unauthenticated operator endpoints publicly.
9. Add Windows acceptance tests for voice, wake word, face, PC control,
   stop/failsafe, autonomy recovery and Android regression.
10. Open a draft PR only after the above checks. Do not merge to main
    automatically.

## Safety and reliability invariants
- Model output is untrusted proposal data, never permission.
- Unknown action classes fail closed.
- Workspace writes remain path-confined and recoverable.
- Tests and system-changing actions require exact, expiring approvals.
- Cyber assessment requires explicit configured scope.
- Stop, pause, cancellation, time and step budgets remain available.
- No self-generated code is merged or published without review.
- Never include credentials, API keys or raw secrets in model context/logs.

## Performance policy
Use local fast paths for simple requests and cloud reasoning for complex work.
Specialists run on demand, not continuously. Limit concurrent model requests,
cap context sizes, and fall back cleanly when cloud services are unavailable.
Treat low-memory machines as service hosts rather than multi-model inference
servers.

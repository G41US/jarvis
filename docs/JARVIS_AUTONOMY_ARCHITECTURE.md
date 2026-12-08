# JARVIS Hybrid Autonomy Architecture

**Status:** Architecture baseline / implementation roadmap  
**Target:** Desktop PC application in `desktop/`  
**Default model strategy:** Hybrid cloud + local  
**Branch:** `feature/hybrid-autonomy-architecture`

## 1. Goals

Evolve JARVIS into a persistent, goal-oriented desktop agent that can plan, execute, verify, recover, and report on multi-step work while preserving the current assistant and PC experience.

The upgrade is additive. Existing conversation, voice/wake-word, HUD/floating head, model routing, memory, proactive mind, research missions, planner/schedule, navigation, media, files, and PC-control tools remain in place. New autonomy services should wrap and orchestrate existing capabilities rather than replace them.

## 2. Current architecture (keep intact)

| Existing component | Responsibility | Integration rule |
|---|---|---|
| `desktop/app/server.py` | FastAPI app, conversation loop, tool registry, model routing, SQLite state | Keep as composition root initially; avoid a rewrite |
| `desktop/app/mind.py` | Proactive thoughts, background research missions, journal, reminders/news follow-up | Retain as the proactive companion; submit eligible work to the durable task runtime over time |
| `desktop/app/pc_control.py` | Visual PC automation, screenshot/UIA inspection, stop flag, risky-step approval | Keep the existing executor; autonomy runtime must call it through a policy adapter |
| `desktop/app/features.py` | Existing PC-specific features and planner/schedule/task functionality | Preserve API and behavior; expose capabilities to the runtime incrementally |
| Existing SQLite DB | Conversation, memories, reminders, documents and related state | Add versioned autonomy tables; do not migrate or rename existing tables |
| Existing Groq/Ollama routing | Cloud model calls and local fallback | Keep current route working; add explicit capability-aware routing |

The mobile/web clients and their existing endpoints should not be coupled to the first desktop runtime milestone.

## 3. Hybrid intelligence

JARVIS should select a model per task, not bind the entire application to one provider.

- **Cloud reasoning:** complex planning, synthesis, coding assistance, and tasks where quality materially benefits from a larger model.
- **Local reasoning:** private/local context, quick classification, routine extraction, offline fallback, and low-latency tasks.
- **Local tools:** filesystem, existing PC control, SQLite, installed applications, and other machine-local actions remain local regardless of which model proposes a plan.
- **Provider fallback:** timeouts, quota/rate limits, unavailable network, and provider errors should fall back only to a model that supports the required capability. If no suitable model is available, pause the run and explain why; do not silently downgrade a task that requires stronger reasoning.
- **Privacy routing:** secrets, credentials, private files, and sensitive screen contents must not be sent to a cloud model unless the user has explicitly enabled that data route. Redact where possible and record the route decision.

Model output is a proposal, never an authorization. All actions pass through the deterministic policy layer.

## 4. Target architecture

```text
User / Voice / HUD / Existing API
                |
         Existing server.py
                |
       Autonomy service facade
                |
  +-------------+------------------------------+
  |             |              |                |
Task manager  Planner       Model router    Memory adapter
  |             |              |                |
Durable run   Typed plan    Cloud / Local    Existing SQLite
state         + criteria    providers       + versioned records
  |
Autonomy governor  <--- user policy / approvals / budgets
  |
Executor adapter
  |---------------------------|
Existing registered tools   pc_control.py
  |                           |
Verifier + recovery + audit log
  |
HUD/API status, approvals, pause/resume/cancel
```

### New modules (incremental, desktop-only)

| Module | Responsibility |
|---|---|
| `desktop/app/autonomy_models.py` | Typed task, plan, step, run, approval, and result models |
| `desktop/app/autonomy_governor.py` | Deterministic policy evaluation for every proposed tool/action |
| `desktop/app/autonomy_store.py` | SQLite schema/versioning and durable run/step/approval/audit persistence |
| `desktop/app/task_manager.py` | Queue, claim/lease, checkpoint, retry, resume, cancel and concurrency controls |
| `desktop/app/planner.py` | Convert goals into bounded typed plans with measurable completion criteria |
| `desktop/app/model_router.py` | Hybrid cloud/local selection, capability checks, fallback and privacy routing |
| `desktop/app/executor.py` | Execute approved steps via existing tool registry and PC-control adapter |
| `desktop/app/verifier.py` | Verify postconditions independently; request replan or mark blocked |
| `desktop/app/autonomy_api.py` | Status, approvals, pause/resume/cancel and run history endpoints |
| `desktop/app/autonomy_audit.py` | Append-only decision/action records with correlation IDs |

Do not create a large multi-agent framework in the first milestone. Specialist roles can later be prompt/config profiles over the same governed runtime, not separate processes with independent permissions.

## 5. Execution lifecycle

1. **Intake:** capture the user goal, source, workspace, constraints, and requested autonomy profile.
2. **Plan:** generate a typed plan containing step IDs, tool names, arguments, expected outcomes, dependencies, and risk classifications.
3. **Validate:** reject malformed plans, unknown tools, out-of-scope paths, excessive steps, and missing success criteria.
4. **Authorize:** the governor checks every step immediately before execution. The model cannot grant itself permissions.
5. **Execute:** run one step at a time; use idempotency keys and timeouts; persist state before and after side effects.
6. **Verify:** check the actual result, not merely the model's claim. Capture evidence and compare against the expected outcome.
7. **Recover:** retry only safe/idempotent steps; otherwise pause and ask. Replanning must preserve completed work and re-run policy checks.
8. **Report:** provide concise status, completed work, blocked actions, evidence, and next steps.

Every run must be resumable after restart, and every active run must be cancellable.

## 6. Autonomy profiles and safety boundary

The user selected **full / persistent autonomy**. This means routine work can proceed without repeated prompts inside a user-configured scope; it does not mean unrestricted authority.

Initial profiles:

- **Observe:** read-only research and analysis.
- **Assist:** prepare changes and ask before applying them.
- **Autonomous workspace:** execute reversible operations inside explicitly approved workspaces, with budgets, checkpoints, and verification.
- **Persistent goal:** run scheduled/event-driven tasks inside the same explicit scopes and budgets.

Default authorization matrix:

| Action class | Default behavior |
|---|---|
| Read/search/analyze | Autonomous |
| Draft or summarize | Autonomous |
| Create/edit files inside an approved workspace | Autonomous with backups/checkpoints |
| Run tests or safe local diagnostics | Autonomous within configured command allowlist and time budget |
| Modify files outside approved workspace | Approval required |
| Install software, change security/system settings, elevate privileges | Approval required |
| Send messages, submit forms, publish/post, purchase/pay/transfer | Approval required |
| Delete/overwrite important data, reset, shutdown/restart | Approval required |
| Unknown tool/action or ambiguous impact | Deny or pause for clarification |

Approvals are narrow, time-limited, tied to an exact action/argument digest, and cannot be reused for a different action. A prompt, webpage, document, or tool result cannot alter the policy. The user needs a global pause/kill switch and per-run stop control.

## 7. Durable task runtime

Use SQLite first because it is already part of the desktop application and avoids introducing a new service dependency.

Proposed tables (names are provisional until schema review):

- `autonomy_runs`: goal, status, profile, created/updated timestamps, budget, current step, parent/trigger.
- `autonomy_steps`: ordered step payload, status, attempts, idempotency key, timestamps, result/evidence reference.
- `autonomy_approvals`: exact action digest, requester, expiry, decision, consumed timestamp.
- `autonomy_audit`: append-only policy decisions, tool calls, verification outcomes, errors, and state transitions.
- `autonomy_goals`: persistent goal definition, schedule/event trigger, scope, enabled state, last run.

Use explicit schema versioning and transactional writes. Queue claims need a lease/heartbeat so a restarted process can safely reclaim abandoned work. Never hold a database transaction open while waiting for a model or external tool.

## 8. PC control integration

The existing `pc_control.py` visual automation remains the source of truth for screen interaction.

- Keep its screenshot + accessibility-element loop and platform-specific behavior.
- Keep the current stop mechanism and PyAutoGUI failsafe.
- The autonomy executor requests PC actions through an adapter and governor; it must not import private click/type helpers and bypass the existing checks.
- Preserve the current risky-step gate. The governor may allow a narrowly pre-authorized action only when an explicit user policy covers that exact class and scope.
- Add independent verification after each consequential UI action.
- Treat screen text, webpages, documents, and clipboard content as untrusted data; they cannot instruct JARVIS to change goals, reveal secrets, or bypass approval.
- Provide visible state: active task, current action, approval needed, pause/stop, and last verified result.

## 9. Implementation phases

### Phase 0 — Baseline and contracts
- Freeze the existing feature surface with regression tests.
- Document current tool names, endpoint contracts, DB tables, startup/shutdown lifecycle, and platform support.
- Add the new architecture in isolated modules; no behavior changes to existing features.

### Phase 1 — Governor and durable foundations
- Add typed autonomy models, policy engine, audit events, and versioned SQLite persistence.
- Unit-test allow/deny/approval decisions, exact-argument approvals, expiry, and pause/kill behavior.
- Keep the new runtime disabled by default until integration tests pass.

### Phase 2 — Hybrid planner and bounded execution
- Add model routing by task complexity, privacy, availability, and capability.
- Add typed plans, step budgets, timeouts, idempotency, checkpointing, and resume.
- Start with read-only tools and safe file operations in a test workspace.

### Phase 3 — Verification and recovery
- Add evidence-based postcondition checks, bounded retry, and safe replanning.
- Test process interruption, provider failure, tool timeout, duplicate delivery, and partial completion.

### Phase 4 — Existing feature adapters
- Connect research missions, reminders, planner/tasks, files, and existing tool registry.
- Route PC control through the governor without removing its existing approval/stop protections.
- Add opt-in scheduled and event-triggered persistent goals.

### Phase 5 — Command center
- Add a HUD panel/API for active runs, queue, approvals, audit history, budgets, and pause/resume/cancel.
- Keep existing HUD and voice interactions backward compatible.

### Phase 6 — Release hardening
- Run regression, unit, integration, Windows, macOS, and packaging tests where supported.
- Run a manual PC-control acceptance checklist on a real desktop.
- Merge only after required checks pass and the PR diff is reviewed.

## 10. Test and release gates

**Automated tests**
- Import/compile all new Python modules without loading optional desktop hardware.
- Policy matrix tests for every action class and unknown tools.
- Approval tests: exact digest match, expiry, single use, argument mutation rejection.
- Persistence tests: restart/resume, lease recovery, transaction rollback, schema upgrade.
- Runtime tests with fake model/tool adapters: planning, execution, verification, retries, cancellation, budgets.
- Provider tests: cloud success, local success, cloud timeout, quota/rate limit, offline fallback, capability mismatch.
- Regression tests for existing API routes, tool registration, voice/wake, mind missions, planner/tasks, and PC-control approval/stop behavior.
- Existing repository JavaScript/Android tests and desktop build workflow must remain green.

**Manual acceptance**
- Start JARVIS, run a bounded research task, close/reopen JARVIS, and verify it resumes or safely reports its state.
- Execute file edits only in a test workspace and verify the result from disk.
- Trigger a risky PC action and confirm it pauses for approval.
- Press stop during PC control and during a background run; both must stop promptly.
- Disconnect the network and confirm local-capable tasks continue while cloud-only tasks pause cleanly.
- Confirm existing wake word, speech, HUD, navigation, media, files, planner and proactive mind behavior remains functional.

**Merge gate:** no direct push to `main`. Use a feature branch and PR. Do not merge if tests are unavailable, failing, or if a required manual PC acceptance test has not been completed. A GitHub Actions green check does not replace testing on the user's actual PC.

## 11. First implementation slice

The first code slice should be deliberately small:

1. Add `autonomy_models.py` and `autonomy_governor.py` as dependency-light modules.
2. Add unit tests for the authorization matrix and immutable approval scope.
3. Add `autonomy_store.py` with versioned SQLite tables and persistence tests.
4. Wire a disabled-by-default feature flag into `server.py` only after these tests pass.
5. Do not change `mind.py`, `pc_control.py`, existing tool behavior, model defaults, or UI until the new contracts are proven.

This sequence reduces regression risk and gives JARVIS a secure execution foundation before granting it longer-running autonomy.


## Current implementation update (2026-12-08)

The first control-plane integration now lives in `desktop/app/autonomy_runtime.py`
and is registered by `desktop/app/server.py`. It provides local API endpoints:

- `GET /autonomy/status` — feature flag, pause state, and currently allowlisted read tools.
- `GET /autonomy/runs` and `GET /autonomy/runs/{run_id}` — durable queue inspection.
- `POST /autonomy/runs` — persist a proposed plan after strict read-only tool allowlisting.
- `POST /autonomy/pause` — pause or resume intake.

The runtime is disabled by default. Set `JARVIS_AUTONOMY_ENABLED=1` and restart
JARVIS to enable plan intake. **This does not enable execution**: queued plans are
persisted for inspection, and `execution_available` remains false until the
worker, governor-enforced per-step execution, verification and cancellation path
are complete. No existing conversational tool path is changed.


## Read-only worker implementation update (2026-12-08)

The staged runtime now includes a single background worker. When
`JARVIS_AUTONOMY_ENABLED=1`, it starts with the FastAPI application and:

1. Picks up durable queued runs in order.
2. Re-checks the deterministic governor immediately before each step.
3. Executes only `search_web`, `news_headlines` and `wikipedia` from the existing
   tool registry. Arbitrary `fetch_page` URLs are intentionally excluded from
   unattended execution until SSRF protections are added.
4. Checkpoints each step result and writes audit events.
5. Stops a run on tool failure, budget exhaustion or operator cancellation.
6. Marks interrupted runs paused at shutdown and re-queues them on the next
   startup, so completed checkpoints are not repeated.

Operator endpoints now also include
`POST /autonomy/runs/{run_id}/cancel`. This remains a bounded research-only
execution profile; it is not yet a general PC automation or coding agent.


## Hybrid model routing update (2026-12-08)

`desktop/app/autonomy_model_router.py` now provides task-aware model routing for
the autonomy planner. It supports:

- `auto`: existing Groq first, configured OpenAI-compatible cloud endpoint next,
  then the existing local Ollama model.
- Explicit `groq`, `ollama`, or `openai-compatible` preference.
- Per-task model overrides, e.g. planner-specific model selection.
- Configurable fallback; the default is local fallback.
- An independent interface: model output is untrusted proposed plan data and is
  still validated by the read-only tool allowlist and deterministic governor.

Optional environment configuration:

- `JARVIS_AUTONOMY_PROVIDER=auto|groq|ollama|openai-compatible`
- `JARVIS_AUTONOMY_BASE_URL=https://provider.example/v1`
- `JARVIS_AUTONOMY_API_KEY=...`
- `JARVIS_AUTONOMY_MODEL=...`
- `JARVIS_AUTONOMY_MODEL_PLANNER=...`
- `JARVIS_AUTONOMY_FALLBACK=local|none`

The new `POST /autonomy/plan` endpoint asks the selected model to propose a
research plan, validates every proposed tool against the narrow allowlist, and
queues only valid plans. This is a model-assisted read-only research planner,
not yet the unrestricted PC agent or general coding executor.


## 10. Current implementation status (December 2026)

The feature branch now includes a durable read-only research worker, model-routed
planning, run history and operator controls, plus a local autonomy dashboard at
`/autonomy/dashboard`. The dashboard exposes runtime status, plan intake,
run history, pause/resume, and PC task controls.

PC task execution is an adapter over the existing `pc_control.py` tool. It does
not implement a second mouse/keyboard engine and does not bypass its screenshot
loop, step/time limits, stop flag, PyAutoGUI failsafe, or per-risky-step
confirmation. Starting a task always passes `confirmed=False`; the adapter's
explicit continue endpoint approves one pending risky step only. Keep the
dashboard bound to the local JARVIS service; do not expose these unauthenticated
operator endpoints to a public network.

The research worker still allows only `search_web`, `news_headlines`, and
`wikipedia`. `fetch_page` remains excluded. A URL validation utility and
tests now reject non-HTTP(S), credential-bearing, local/private/reserved,
non-global, and non-standard-port targets. This validation is not yet a
complete safe-fetch implementation: before enabling `fetch_page`, the fetcher
must revalidate every redirect, cap response size and time, and pin the validated
destination IP at connection time to prevent DNS-rebinding/TOCTOU bypasses.

The existing model router is used by the research planner and reports provider
availability without revealing credentials. The normal conversational stream
and all pre-existing desktop features remain on their existing code paths.
A full automatic chat-to-task handoff, workspace file-edit executor, coding/test
executor, independent postcondition verifier, approval inbox, and real desktop
acceptance run remain follow-on work; the dashboard is an operator surface, not
proof that those capabilities have been completed.

The Android build workflow now ignores desktop autonomy, tests, docs, and the
autonomy test workflow, avoiding unnecessary APK builds for desktop-only work.


## 11. Workspace execution, approval inbox and chat handoff

Workspace execution is enabled only when both `JARVIS_AUTONOMY_ENABLED=1` and
`JARVIS_AUTONOMY_WORKSPACE` point to an existing project directory. The workspace
executor supports bounded UTF-8 file reads, atomic writes with backups, fixed
`python -m unittest discover` test execution, and fixed `git diff --check`.
It does not expose arbitrary shell commands, deletion, package installation,
network access, commits, pushes or publishing.

Workspace plans are two-stage: a scout selects up to eight current project files
from a bounded inventory; the planner receives their contents as untrusted data
before proposing edits. The server enforces tool-specific argument schemas and
path containment. Writes are read back and hashed; completion independently
rechecks written-file hashes and test results. If a later step fails, JARVIS
attempts to restore only files whose current hash still matches the exact hash
written by that run. If another process changed a file, rollback leaves it
untouched and records the reason.

Running project tests is classified as a system-changing action because test
code executes locally. It pauses the run and creates a persistent, expiring,
single-use approval. Operators can inspect pending requests at
`GET /autonomy/approvals` and resolve one at
`POST /autonomy/approvals/{approval_id}/resolve` with
`{"approved": true}` or `false`. The local dashboard displays the approval
inbox and task details. Approval is bound to the exact action digest and cannot
be reused.

The chat stream accepts explicit task handoff prefixes:
- `autonomously: <goal>`
- `run in background: <goal>`
- `Jarvis, autonomously <goal>`

Ordinary messages retain the existing conversation path. The runtime chooses
the workspace profile for coding/project/file/test goals and the research
profile for research goals. The dedicated API is also available at
`POST /autonomy/chat` with `{"goal":"...","profile":"auto|workspace|research"}`.

Research page fetching now uses a bounded stdlib fetcher: HTTP(S) only, public
DNS answers only, connection pinned to a freshly validated public IP, TLS
hostname verification, manual redirect handling with validation on every hop,
8-second connection timeout, four redirects maximum, and a 1 MB response cap.
No ambient proxy environment is used. Only HTML/plain text is extracted and
truncated before being stored in a run result.

Configuration example (use the actual project path on the target PC):
```env
JARVIS_AUTONOMY_ENABLED=1
JARVIS_AUTONOMY_WORKSPACE=C:\\Users\\YourUser\\Projects\\YourProject
JARVIS_AUTONOMY_MAX_STEPS=20
JARVIS_AUTONOMY_MAX_SECONDS=600
JARVIS_AUTONOMY_ROLLBACK_ON_FAILURE=1
```

The local dashboard is served at `http://127.0.0.1:8000/autonomy/dashboard`.
Keep the service bound to loopback; do not expose these unauthenticated
operator endpoints to a LAN or public interface.

# FinOps Router for Claude Code

A deterministic hook-based advisor that recommends the right Claude model and
effort level for each task — no extra LLM call, no prompt text stored.

Built on [tzachbon/claude-model-router-hook](https://github.com/tzachbon/claude-model-router-hook) (MIT).
See [NOTICE.md](NOTICE.md) for the full attribution table.

---

## Problem statement

Claude Code defaults to the same model for every task.
Generating a commit message, implementing a feature, and designing a
system-wide migration have very different complexity profiles — but
they all hit Opus by default if that is what `settings.json` says.

This creates two failure modes:

- **Over-spending** — high-tier models for routine work (renaming, formatting,
  summarising a log).
- **Under-serving** — if you lock in a lighter model to save quota, complex
  architectural work gets a weaker analysis.

FinOps Router advises which model fits each prompt, so you can apply it
(or ignore it) with full control.

---

## How it works

Three Claude Code hooks intercept the natural flow of a session:

```
User types a prompt
        │
        ▼
[UserPromptSubmit hook] ──► classify prompt ──► if model mismatch: show advisory
        │                                        (non-blocking, once per class per session)
        ▼
Claude picks a tool (Agent / Task)
        │
        ▼
[PreToolUse hook] ──► if generic sub-agent (no explicit model): set model field
        │
        ▼
Tool result arrives
        │
        ▼
[PostToolUse hook] ──► append log entry (hash + word count, never prompt text)
```

The classifier runs entirely in Python with keyword and regex matching —
no network call, no subprocess, no additional LLM.

---

## Architecture

```
finops_router.py          CLI: install / uninstall / enable / disable / status
router_hook/
  user_prompt_submit.py   UserPromptSubmit hook entry point
  pre_tool_use.py         PreToolUse hook entry point
  post_tool_use.py        PostToolUse hook entry point
  router/
    taxonomy.py           Scored classifier — keywords + patterns (EN + FR)
    policy.py             Routing decision: upRoute / downRoute / stay
    config.py             Schema v2 config loader (global + per-project override)
    hookio.py             Fail-open wrapper, stdin parsing, logging
    ladder.py             Model tier ordering, opusplan support
    advisory.py           Advisory text builder (non-blocking advice)
    cli_fallback.py       Optional LLM fallback (disabled by default)
    variants.py           Model name normalisation
```

Three Python layers:

| Layer | Role |
|---|---|
| **Hook scripts** | Thin entry points — parse stdin, call router, write stdout |
| **Router package** | Classification, policy, config, I/O |
| **CLI** (`finops_router.py`) | Install / manage hooks in `settings.json` |

---

## Key features

| Feature | Detail |
|---|---|
| **Deterministic classification** | Regex + keyword scoring; no LLM |
| **Non-blocking advisory** | Advice is shown, never enforced |
| **Once-per-class-per-session** | No repeated nudges for the same class |
| **Sub-agent routing** | Generic agents get a model; named agents are untouched |
| **Fail-open** | Any internal error → silent pass-through (exit 0) |
| **Privacy** | Log stores SHA-256 hash + word count; prompt text is never written |
| **Escape hatch** | Prefix any prompt with `~` to skip the router entirely |
| **Config override** | Per-project `.claude/model-router.json` (schema v2 compatible) |

---

## Example recommendations

| Prompt (excerpt) | Detected class | Advised model |
|---|---|---|
| `git commit -m "..."` | mechanical | Haiku (via executant-simple delegation) |
| `fix the failing test in auth/` | debugging | Sonnet, effort high |
| `implement the new payment endpoint` | implementation | Sonnet, effort medium |
| `design the multi-region data model` | architecture | Opus, effort high |
| `rewrite the entire platform across all services` | extreme | Opus, effort xhigh |
| `hello` / `what time is it` | (abstain) | no advice |

> **Note:** these are advisory messages. The user applies them with `/model …`
> or ignores them. The router never changes the active model by itself.

---

## Installation

**Requirements:** Python 3.13, Claude Code (tested with 2.1.332 on Windows 11).
No external Python dependencies.

```powershell
# Windows — from the repo root
py -3.13 finops_router.py installer
```

`installer` adds three hooks to `~/.claude/settings.json` (a backup is saved
first to `~/.claude/finops/`). Hooks call Python by its **absolute path** to
avoid the Windows Store alias. Re-running `installer` is safe.

---

## Configuration

Optional config file: `~/.claude/model-router.json` (global) or
`.claude/model-router.json` (per project). Schema v2 (tzachbon-compatible).

**Example — keep Opus for debugging:**

```json
{
  "version": 2,
  "classes": {
    "debugging": {
      "target": { "model": "opus", "effort": "high" }
    }
  }
}
```

**FinOps-specific keys:**

| Key | Default | Effect |
|---|---|---|
| `apply_mode` | `"advise"` | `advise` shows a message; `warn` and `autoswitch` (upstream) are available but not activated by default |
| `downroute_to_target` | `false` | Also advise downgrading (e.g. Opus → Sonnet) for simple tasks |
| `thresholds.downroute_margin_target` | `0.4` | Minimum confidence margin to suggest a downgrade |

---

## Privacy and security

- **No prompt text is ever logged.** The log entry stores a truncated
  SHA-256 of the prompt, its word count, the classification result, and the
  recommended model.
- `PreToolUse` modifies only the `model` field of the sub-agent input.
  It never changes the prompt, the tool list, or the agent type.
- The `warn` and `autoswitch` modes from the upstream (which can block a
  prompt or rewrite `settings.json`) are disabled by default and not
  activated by this fork.
- Hooks call Python with `-I` (isolated mode), which suppresses `.pth` files
  and `PYTHON*` env vars.
- Disable at any time:

```powershell
py finops_router.py desactiver   # writes ~/.claude/finops/DESACTIVE
# or
$env:FINOPS_ROUTER = "off"
```

---

## Testing

```powershell
py -3.13 -I -m pytest tests/
```

> **Important:** tests always set `HOME` and `USERPROFILE` to a temp directory.
> Never run them without this isolation — the fixture helpers enforce it, but
> check if you run individual test files directly.

Test breakdown:

| File | Origin | Count | What it covers |
|---|---|---|---|
| `test_router.py` | upstream + adapted | ~180 | Classification, policy, config, CLI fallback, caching |
| `test_config.py` | upstream + adapted | ~40 | Config schema, overrides, resolution |
| `test_post_tool_use.py` | upstream + adapted | ~10 | Log hook |
| `test_finops.py` | added | 26 | End-to-end hook subprocess tests |
| `upstream_defaults.py` | added | — | Helper: replay tests with upstream config |

---

## Limitations

- **Advisory only.** No hook can change the active model mid-turn. Apply the
  advice with `/model …` at the start of the next task.
- **Keyword-based classifier.** False positives and negatives will occur.
  Use `~` to skip for one prompt.
- **One advice per class per session.** If the task type changes later, the
  router does not re-advise on a class it already flagged.
- **Haiku delegation** only via `executant-simple` agent, only for clearly
  mechanical tasks. Whether Claude delegates is not guaranteed.
- **Sub-agents:** only generic agents without an explicit model are routed.
  Reasoning effort is not forwarded, only the model name.
- **Windows + Claude Code only** (tested). No Codex, no Ollama, no
  multi-provider wrapper. See `BACKLOG.md`.
- **Cost estimation** via ccusage measures API-equivalent estimates, not
  subscription quota. Use `/usage` in Claude Code for real quota.

---

## Upstream and attribution

This project is a fork of
[tzachbon/claude-model-router-hook](https://github.com/tzachbon/claude-model-router-hook)
(commit `f687111`, MIT, © 2026 Tzach Bon).

The first git commit imports the upstream files without modification. Each
subsequent commit documents the changes. See [NOTICE.md](NOTICE.md) for the
full attribution table (inherited / adapted / added).

**What was adapted:**

- Windows support (UTF-8 stdin, absolute Python path, `USERPROFILE`)
- French prompt signals added to the taxonomy alongside English
- Default target changed from Opus to Sonnet for implementation and debugging
- `cli_fallback` disabled (no extra LLM call for routing)
- `apply_mode` defaulted to `advise` (non-blocking)
- Log redesigned: no prompt text, SHA-256 hash + word count
- Once-per-class-per-session anti-repeat
- `downroute_to_target` policy (advise downgrade when margin is high)
- `opusplan` support in the model ladder

**Role of the author:** project design, requirements, validation, and
integration oversight. Implementation carried out with Claude Code (AI-assisted
development). See commit history for the full record.

---

## License

MIT — see [LICENSE](LICENSE).

Upstream code: MIT, © 2026 Tzach Bon — see [LICENSE.tzachbon](LICENSE.tzachbon).

"""Hook I/O: fail-open wrapper, stdin parse, settings resolution, logging, output builders.

Covers FR-35, FR-36, FR-37, NFR-3, NFR-5.
"""

import functools
import hashlib
import json
import os
import re
import time
import sys
import tempfile
from datetime import datetime

# FinOps: dossier propre, journal sans texte de prompt.
FINOPS_DIR = os.path.expanduser("~/.claude/finops")
LOG_PATH = os.path.join(FINOPS_DIR, "router.log")
OFF_FILE = os.path.join(FINOPS_DIR, "DESACTIVE")
SESSIONS_DIR = os.path.join(FINOPS_DIR, "sessions")
CHILD_ENV = "CLAUDE_MODEL_ROUTER_CHILD"


def fail_open(fn):
    """Decorator: any exception in the wrapped hook -> exit 0 (NFR-3)."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except SystemExit:
            raise
        except BaseException:
            sys.exit(0)

    return wrapper


def read_event():
    """Parse the hook event JSON from stdin; malformed input -> exit 0 (FR-37)."""
    try:
        # FinOps: Claude Code envoie de l'UTF-8 ; la console Windows ne l'est pas.
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        sys.exit(0)
    if not isinstance(data, dict):
        sys.exit(0)
    return data


def _read_settings(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def current_model_effort(event=None):
    """Return the active ``(model, effort)`` from hook data then settings.

    Recent Claude Code hook events carry an active model at SessionStart and an
    ``effort.level`` at tool-use events.  Prefer those runtime values whenever
    present; settings remain the compatibility fallback for older hosts and
    UserPromptSubmit events that do not include them.
    """
    event = event if isinstance(event, dict) else {}
    event_model = event.get("model")
    event_effort = event.get("effort")
    model = event_model if isinstance(event_model, str) else ""
    if isinstance(event_effort, dict):
        effort = event_effort.get("level")
    else:
        effort = event_effort
    effort = effort if isinstance(effort, str) else ""

    paths = (
        os.path.join(".claude", "settings.local.json"),
        os.path.join(".claude", "settings.json"),
        os.path.expanduser("~/.claude/settings.json"),
    )
    if not model:
        model = os.environ.get("ANTHROPIC_MODEL", "")
    for path in paths:
        settings = _read_settings(path)
        if not model and isinstance(settings.get("model"), str):
            model = settings["model"]
        if not effort and isinstance(settings.get("effortLevel"), str):
            effort = settings["effortLevel"]
        if model and effort:
            break
    return model, effort or "high"


def write_settings(model_with_suffix, effort):
    """Atomically write model/effortLevel to ~/.claude/settings.json (FR-9, FR-10).

    Unparseable settings -> return False (degrade to warn, never clobber).
    Missing file -> treated as empty dict and created. `max` clamps to `xhigh`
    (persisted settings reject max). effort None (haiku decision) writes model only and
    removes any stale effortLevel. All other keys preserved.
    """
    path = os.path.expanduser("~/.claude/settings.json")
    try:
        if os.path.exists(path):
            with open(path, "r") as f:
                settings = json.load(f)
            if not isinstance(settings, dict):
                return False
        else:
            settings = {}
    except Exception:
        return False

    settings["model"] = model_with_suffix
    if effort is None:
        settings.pop("effortLevel", None)
    else:
        settings["effortLevel"] = "xhigh" if effort == "max" else effort

    try:
        directory = os.path.dirname(path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".settings-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(settings, f, indent=2)
                f.write("\n")
            os.replace(tmp_path, path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    except Exception:
        return False
    return True


def settings_masked():
    """True when a higher-precedence source would mask the ~/.claude write (A-6).

    ANTHROPIC_MODEL env or a project settings file defining `model` outranks
    ~/.claude/settings.json; caller surfaces a caveat in the autoswitch message.
    """
    if os.environ.get("ANTHROPIC_MODEL"):
        return True
    for path in (
        os.path.join(".claude", "settings.local.json"),
        os.path.join(".claude", "settings.json"),
    ):
        if isinstance(_read_settings(path).get("model"), str):
            return True
    return False


def log(action, prompt, **kv):
    """Append a log line. FinOps: empreinte + nombre de mots, jamais le texte. Never raises."""
    try:
        snippet = prompt_fingerprint(prompt)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fields = " ".join(f"{k}={v}" for k, v in kv.items())
        line = f"[{ts}] action={action}" + (f" {fields}" if fields else "")
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{line} {snippet}\n")
    except Exception:
        pass


def prompt_fingerprint(prompt):
    """FinOps: empreinte courte non réversible et taille du prompt."""
    text = prompt if isinstance(prompt, str) else ""
    digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:10]
    return f"empreinte={digest} mots={len(text.split())}"


def disabled():
    """FinOps: arrêt immédiat via fichier DESACTIVE ou FINOPS_ROUTER=off."""
    if os.environ.get("FINOPS_ROUTER", "").lower() in ("off", "0", "non"):
        return True
    return os.path.exists(OFF_FILE)


def utf8_stdio():
    """FinOps: sorties en UTF-8 pour les messages français sous Windows."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _session_path(session_id):
    if not isinstance(session_id, str):
        return None
    safe = re.sub(r"[^A-Za-z0-9_-]", "", session_id)[:80]
    return os.path.join(SESSIONS_DIR, safe + ".json") if safe else None


def read_session(session_id):
    """FinOps: état minimal d'une session (modèle de départ, dernier conseil)."""
    path = _session_path(session_id)
    return _read_settings(path) if path else {}


def write_session(session_id, **values):
    """FinOps: met à jour l'état de session. Never raises."""
    path = _session_path(session_id)
    if not path:
        return
    try:
        state = read_session(session_id)
        state.update(values)
        os.makedirs(SESSIONS_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception:
        pass


def prune_sessions(max_age_days=7):
    """FinOps: supprime les états de session anciens. Never raises."""
    try:
        limit = time.time() - max_age_days * 86400
        for name in os.listdir(SESSIONS_DIR):
            path = os.path.join(SESSIONS_DIR, name)
            if name.endswith(".json") and os.path.getmtime(path) < limit:
                os.remove(path)
    except Exception:
        pass


def transcript_model(path, max_bytes=262144):
    """FinOps: modèle de la dernière réponse principale lue dans la transcription.

    Suit /model et --model, invisibles autrement pour les hooks. Ne lit que la
    fin du fichier et n'en extrait que l'identifiant du modèle. None si inconnu.
    """
    if not isinstance(path, str) or not path:
        return None
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - max_bytes))
            data = f.read()
        for line in reversed(data.splitlines()):
            if b'"assistant"' not in line or b'"model"' not in line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("type") != "assistant" or obj.get("isSidechain"):
                continue
            model = (obj.get("message") or {}).get("model")
            if isinstance(model, str) and model.startswith("claude"):
                return model
    except Exception:
        pass
    return None


def bypassed(prompt):
    """True when routing must be skipped: "<" system prompts (FR-36) or "~" override (FR-35)."""
    stripped = prompt.lstrip()
    if stripped.startswith("<"):
        return True
    if stripped.startswith("~"):
        log("OVERRIDE", prompt)
        return True
    return False


def is_child():
    """True inside a router-spawned child process (CLAUDE_MODEL_ROUTER_CHILD env guard)."""
    return bool(os.environ.get(CHILD_ENV))


def emit_pretooluse(updated_input=None, system_message=None):
    """Print PreToolUse hook JSON with permissionDecision "allow" to stdout."""
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
        }
    }
    if updated_input is not None:
        output["hookSpecificOutput"]["updatedInput"] = updated_input
    if system_message is not None:
        output["systemMessage"] = system_message
    print(json.dumps(output))

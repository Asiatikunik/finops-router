#!/usr/bin/env python3
"""Pilotage du routeur FinOps pour Claude Code.

    py finops_router.py etat          état, hooks installés, dernières lignes du journal
    py finops_router.py desactiver    arrêt immédiat (fichier DESACTIVE), sans toucher settings.json
    py finops_router.py activer       supprime le fichier DESACTIVE
    py finops_router.py installer     ajoute les hooks dans ~/.claude/settings.json (sauvegarde avant)
    py finops_router.py desinstaller  retire les hooks FinOps de ~/.claude/settings.json (sauvegarde avant)

Bibliothèque standard uniquement.
"""

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOOKS_DIR = ROOT / "router_hook"
MARKER = (ROOT / "router_hook").as_posix() + "/"
CLAUDE_DIR = Path.home() / ".claude"
SETTINGS = CLAUDE_DIR / "settings.json"
FINOPS_DIR = CLAUDE_DIR / "finops"
OFF_FILE = FINOPS_DIR / "DESACTIVE"
LOG = FINOPS_DIR / "router.log"

# (événement, matcher, script, timeout en secondes)
HOOKS = [
    ("UserPromptSubmit", None, "user_prompt_submit.py", 10),
    ("PreToolUse", "Agent|Task", "pre_tool_use.py", 10),
    ("PostToolUse", "Agent|Task", "post_tool_use.py", 5),
]


def _command(script):
    python = Path(sys.executable).as_posix()
    target = (HOOKS_DIR / script).as_posix()
    return f'"{python}" -I "{target}"'


def _load_settings():
    if not SETTINGS.exists():
        return {}
    with open(SETTINGS, encoding="utf-8") as f:
        return json.load(f)


def _backup():
    if SETTINGS.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = FINOPS_DIR / f"settings-avant-{stamp}.json"
        FINOPS_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SETTINGS, dest)
        return dest
    return None


def _write_settings(data):
    tmp = SETTINGS.with_suffix(".json.finops-tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, SETTINGS)


def _strip(data):
    """Retire toute entrée de hook FinOps ; renvoie le nombre retiré."""
    removed = 0
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return 0
    for event in list(hooks):
        groups = hooks[event]
        if not isinstance(groups, list):
            continue
        kept_groups = []
        for group in groups:
            inner = group.get("hooks", []) if isinstance(group, dict) else []
            kept = [h for h in inner if MARKER not in str(h.get("command", ""))]
            removed += len(inner) - len(kept)
            if kept:
                group["hooks"] = kept
                kept_groups.append(group)
            elif not inner:
                kept_groups.append(group)
        if kept_groups:
            hooks[event] = kept_groups
        else:
            del hooks[event]
    if not hooks:
        del data["hooks"]
    return removed


def installer():
    data = _load_settings()
    backup = _backup()
    _strip(data)
    hooks = data.setdefault("hooks", {})
    for event, matcher, script, timeout in HOOKS:
        group = {"hooks": [{"type": "command", "command": _command(script), "timeout": timeout}]}
        if matcher:
            group = {"matcher": matcher, **group}
        hooks.setdefault(event, []).append(group)
    _write_settings(data)
    print(f"Hooks FinOps installés dans {SETTINGS}")
    if backup:
        print(f"Sauvegarde : {backup}")
    print("Effet : nouvelles sessions Claude Code (ou /hooks pour recharger).")


def desinstaller():
    data = _load_settings()
    backup = _backup()
    removed = _strip(data)
    _write_settings(data)
    print(f"{removed} hook(s) FinOps retiré(s) de {SETTINGS}")
    if backup:
        print(f"Sauvegarde : {backup}")


def desactiver():
    FINOPS_DIR.mkdir(parents=True, exist_ok=True)
    OFF_FILE.write_text("Routeur FinOps désactivé. Supprimer ce fichier pour réactiver.\n", encoding="utf-8")
    print("Routeur FinOps DÉSACTIVÉ (effet immédiat, prompt suivant).")


def activer():
    if OFF_FILE.exists():
        OFF_FILE.unlink()
    print("Routeur FinOps ACTIVÉ.")


def etat():
    installed = 0
    try:
        installed = sum(
            MARKER in str(h.get("command", ""))
            for groups in _load_settings().get("hooks", {}).values()
            for g in groups if isinstance(g, dict)
            for h in g.get("hooks", [])
        )
    except Exception as exc:  # settings illisible
        print(f"settings.json illisible : {exc}")
    print(f"Hooks installés : {installed}/{len(HOOKS)}")
    print(f"Interrupteur   : {'DÉSACTIVÉ' if OFF_FILE.exists() else 'actif'}"
          + (" (FINOPS_ROUTER=off dans l'environnement)" if os.environ.get("FINOPS_ROUTER", "").lower() in ("off", "0", "non") else ""))
    if LOG.exists():
        lines = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        print(f"Journal        : {LOG} ({len(lines)} lignes)")
        for line in lines[-5:]:
            print("  " + line)


COMMANDS = {
    "etat": etat, "activer": activer, "desactiver": desactiver,
    "installer": installer, "desinstaller": desinstaller,
}

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    COMMANDS[sys.argv[1]]()

"""Tests FinOps V0 : hooks lancés en sous-processus avec la configuration livrée.

Chaque test utilise un dossier personnel temporaire (HOME et USERPROFILE) :
aucune écriture dans le vrai ~/.claude.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, "router_hook")
CLI = os.path.join(ROOT, "finops_router.py")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = self._tmp.name
        os.makedirs(os.path.join(self.home, ".claude"))
        self.cwd = os.path.join(self.home, "projet")
        os.makedirs(self.cwd)
        self.settings_model("opusplan")

    def tearDown(self):
        self._tmp.cleanup()

    def settings_model(self, model):
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"model": model}, f)

    def env(self, **extra):
        env = dict(os.environ)
        env.update(HOME=self.home, USERPROFILE=self.home)
        for key in ("CLAUDE_MODEL_ROUTER_CHILD", "ANTHROPIC_MODEL", "FINOPS_ROUTER",
                    "CLAUDE_CODE_SUBAGENT_MODEL", "CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA"):
            env.pop(key, None)
        env.update(extra)
        return env

    def run_hook(self, script, payload, **env):
        payload.setdefault("cwd", self.cwd)
        proc = subprocess.run(
            [sys.executable, "-I", os.path.join(HOOKS, script)],
            input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            capture_output=True, env=self.env(**env), cwd=self.cwd,
        )
        out = proc.stdout.decode("utf-8")
        return proc.returncode, (json.loads(out) if out.strip() else None)

    def prompt(self, text, session="s1", mode="default"):
        return self.run_hook("user_prompt_submit.py", {
            "hook_event_name": "UserPromptSubmit", "prompt": text,
            "session_id": session, "permission_mode": mode,
        })

    def log(self):
        path = os.path.join(self.home, ".claude", "finops", "router.log")
        return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


class TestConseil(Base):
    IMPL = "Implémente la fonction de validation du formulaire et ajoute les tests"
    ARCHI = ("Quelle approche pour la sécurité de l'authentification ? "
             "Fais une étude des compromis d'architecture et propose un modèle de menace")

    def test_opusplan_hors_plan_implementation_silencieux(self):
        code, out = self.prompt(self.IMPL)
        self.assertEqual(code, 0)
        self.assertIsNone(out)

    def test_opus_implementation_conseille_sonnet_sans_bloquer(self):
        self.settings_model("opus")
        code, out = self.prompt(self.IMPL)
        self.assertEqual(code, 0)  # jamais bloquant
        self.assertIn("sonnet", out["systemMessage"])
        self.assertIn("/model sonnet", out["systemMessage"])
        # même conseil dans la même session : silence
        code, out = self.prompt(self.IMPL + " maintenant")
        self.assertEqual(code, 0)
        self.assertIsNone(out)
        # autre session : conseil de nouveau
        _, out = self.prompt(self.IMPL, session="s2")
        self.assertIn("sonnet", out["systemMessage"])

    def test_opusplan_architecture_conseille_mode_plan(self):
        code, out = self.prompt(self.ARCHI)
        self.assertEqual(code, 0)
        self.assertIn("mode plan", out["systemMessage"])
        self.assertIn("opus", out["systemMessage"])

    def test_opusplan_en_mode_plan_architecture_silencieux(self):
        code, out = self.prompt(self.ARCHI, mode="plan")
        self.assertEqual(code, 0)
        self.assertIsNone(out)

    def test_debogage_accents_utf8(self):
        self.settings_model("haiku")
        _, out = self.prompt("Corrige la régression : le service plante avec une erreur au démarrage")
        self.assertIn("sonnet", out["systemMessage"])
        self.assertIn("débogage", out["systemMessage"])

    def test_anglais_toujours_pris_en_charge(self):
        self.settings_model("opus")
        _, out = self.prompt("Implement the parser function and add tests for the endpoint")
        self.assertIn("sonnet", out["systemMessage"])

    def test_mecanique_net_suggere_delegation_haiku(self):
        self.settings_model("sonnet")
        _, out = self.prompt("Renomme le fichier utils.py en outils.py puis reformate les imports")
        self.assertNotIn("systemMessage", out)
        self.assertIn("executant-simple", out["hookSpecificOutput"]["additionalContext"])

    def test_salutation_abstention(self):
        self.settings_model("opus")
        self.assertEqual(self.prompt("Bonjour, merci pour hier"), (0, None))

    def test_tilde_force_le_passage(self):
        self.settings_model("opus")
        self.assertEqual(self.prompt("~" + self.IMPL), (0, None))
        self.assertIn("action=OVERRIDE", self.log())

    def test_interrupteur_fichier(self):
        self.settings_model("opus")
        os.makedirs(os.path.join(self.home, ".claude", "finops"))
        open(os.path.join(self.home, ".claude", "finops", "DESACTIVE"), "w").close()
        self.assertEqual(self.prompt(self.IMPL), (0, None))
        self.assertEqual(self.log(), "")

    def test_interrupteur_variable(self):
        self.settings_model("opus")
        code, out = self.run_hook("user_prompt_submit.py", {
            "prompt": self.IMPL, "session_id": "s1"}, FINOPS_ROUTER="off")
        self.assertEqual((code, out), (0, None))

    def test_journal_sans_texte_de_prompt(self):
        self.settings_model("opus")
        secret = "Implémente la fonction motdepasse-ZX81 et ajoute les tests"
        self.prompt(secret)
        log = self.log()
        self.assertIn("action=ADVISE->sonnet", log)
        self.assertIn("empreinte=", log)
        self.assertNotIn("ZX81", log)
        self.assertNotIn("Implémente", log)

    def transcript(self, *models):
        path = os.path.join(self.home, "t.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for model in models:
                f.write(json.dumps({"type": "user", "message": {"content": "secret"}}) + "\n")
                f.write(json.dumps({"type": "assistant", "message": {"model": model}}) + "\n")
            f.write(json.dumps({"type": "assistant", "isSidechain": True,
                                "message": {"model": "claude-haiku-4-5"}}) + "\n")
        return path

    def prompt_t(self, text, transcript, mode="default"):
        return self.run_hook("user_prompt_submit.py", {
            "prompt": text, "session_id": "t1", "permission_mode": mode,
            "transcript_path": transcript})

    def test_modele_reel_lu_dans_la_transcription(self):
        self.settings_model("sonnet")
        _, out = self.prompt_t(self.IMPL, self.transcript("claude-sonnet-5-5", "claude-opus-5-5"))
        self.assertIn("session : claude-opus-5-5", out["systemMessage"])

    def test_opusplan_passe_sur_opus_conseille_retour(self):
        _, out = self.prompt_t(self.IMPL, self.transcript("claude-opus-5-5"))
        self.assertIn("/model opusplan", out["systemMessage"])

    def test_opusplan_en_plan_prime_sur_la_transcription(self):
        code, out = self.prompt_t(self.ARCHI, self.transcript("claude-sonnet-5-5"), mode="plan")
        self.assertEqual((code, out), (0, None))

    def test_transcription_absente_ou_invalide(self):
        self.settings_model("opus")
        _, out = self.prompt_t(self.IMPL, os.path.join(self.home, "absent.jsonl"))
        self.assertIn("session : opus", out["systemMessage"])

    def test_entree_invalide_fail_open(self):
        proc = subprocess.run([sys.executable, "-I", os.path.join(HOOKS, "user_prompt_submit.py")],
                              input=b"pas du json", capture_output=True, env=self.env())
        self.assertEqual((proc.returncode, proc.stdout), (0, b""))


class TestSousAgents(Base):
    def spawn(self, prompt, **tool_input):
        tool_input["prompt"] = prompt
        return self.run_hook("pre_tool_use.py", {
            "hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": tool_input})

    def test_generique_implementation_vers_sonnet(self):
        code, out = self.spawn("Implémente le composant de pagination et écris ses tests",
                               subagent_type="general-purpose")
        self.assertEqual(code, 0)
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["model"], "sonnet")
        self.assertNotIn("systemMessage", out)  # pas de bruit sur les variantes

    def test_architecture_vers_opus(self):
        _, out = self.spawn("Évalue les compromis d'architecture et la stratégie de sécurité "
                            "pour la refonte du module d'authentification")
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["model"], "opus")

    def test_mecanique_net_vers_haiku(self):
        _, out = self.spawn("Renomme le fichier a.py en b.py puis reformate les imports")
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["model"], "haiku")

    def test_mecanique_faible_reste_sur_sonnet(self):
        _, out = self.spawn("Renomme la variable total dans le module de facturation")
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["model"], "sonnet")

    def test_agent_nomme_conserve_son_modele(self):
        code, out = self.spawn("Implémente le composant et écris ses tests",
                               subagent_type="executant-simple")
        self.assertEqual((code, out), (0, None))

    def test_modele_explicite_respecte(self):
        _, out = self.spawn("Implémente le composant et écris ses tests", model="opus")
        self.assertNotIn("updatedInput", (out or {}).get("hookSpecificOutput", {}))

    def test_interrupteur(self):
        code, out = self.run_hook("pre_tool_use.py", {"tool_name": "Agent", "tool_input": {
            "prompt": "Implémente le composant et écris ses tests"}}, FINOPS_ROUTER="off")
        self.assertEqual((code, out), (0, None))


class TestInstallation(Base):
    def cli(self, *args):
        proc = subprocess.run([sys.executable, "-I", CLI, *args], capture_output=True,
                              env=self.env())
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return proc.stdout.decode("utf-8")

    def settings(self):
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_installer_idempotent_et_desinstaller_preserve_le_reste(self):
        existing = {"model": "opusplan", "hooks": {"Stop": [
            {"hooks": [{"type": "command", "command": "echo autre"}]}]}}
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump(existing, f)
        self.cli("installer")
        self.cli("installer")
        data = self.settings()
        self.assertEqual(data["model"], "opusplan")
        for event in ("UserPromptSubmit", "PreToolUse", "PostToolUse"):
            self.assertEqual(len(data["hooks"][event]), 1, event)
        self.assertIn("-I", data["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"])
        self.assertIn("3/3", self.cli("etat"))
        self.cli("desinstaller")
        self.assertEqual(self.settings(), existing)
        backups = [n for n in os.listdir(os.path.join(self.home, ".claude", "finops"))
                   if n.startswith("settings-avant-")]
        self.assertTrue(backups)

    def test_desactiver_activer(self):
        off = os.path.join(self.home, ".claude", "finops", "DESACTIVE")
        self.cli("desactiver")
        self.assertTrue(os.path.exists(off))
        self.assertIn("DÉSACTIVÉ", self.cli("etat"))
        self.cli("activer")
        self.assertFalse(os.path.exists(off))


if __name__ == "__main__":
    unittest.main()

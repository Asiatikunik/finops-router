"""Rejoue les tests amont avec la configuration d'origine de tzachbon.

Les tests amont vérifient le moteur ; les réglages FinOps (cibles Sonnet,
mode conseil, pas de repli LLM, descente vers la cible) sont couverts par
test_finops.py. Sans cette substitution, ils échoueraient sur des choix
volontaires, pas sur des régressions.
"""
import copy

from router import advisory, config, policy

UPSTREAM_TARGETS = {
    "mechanical": {"model": "haiku"},
    "implementation": {"model": "opus", "effort": "medium"},
    "debugging": {"model": "opus", "effort": "high"},
    "architecture": {"model": "opus", "effort": "xhigh"},
    "extreme": {"model": "opus", "effort": "max"},
}


def install():
    d = copy.deepcopy(config.FINOPS_DEFAULTS)
    d["apply_mode"] = "warn"
    d["classifier"]["cli_fallback"] = True
    d.pop("downroute_to_target", None)
    for klass, target in UPSTREAM_TARGETS.items():
        d["classes"][klass]["target"] = dict(target)
    config.DEFAULTS = d
    policy.DEFAULTS = d
    advisory.DEFAULTS = d

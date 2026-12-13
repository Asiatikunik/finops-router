# Attribution

Le dossier `router_hook/` et les tests `tests/test_router.py`, `tests/test_config.py`,
`tests/test_post_tool_use.py` proviennent de
[tzachbon/claude-model-router-hook](https://github.com/tzachbon/claude-model-router-hook)
(licence MIT, © 2026 Tzach Bon), commit `f687111e1bd1947df23d676354afc99467294a39`
(29/08/2026). Licence d'origine conservée telle quelle : `LICENSE.tzachbon`.

L'historique git sépare le code importé sans modification (premier commit) des
adaptations FinOps (commits suivants), ce qui permet de voir chaque changement
avec `git diff`.

## Repris sans changement
`router/advisory.py`, `router/cli_fallback.py` (désactivé par configuration),
`router/variants.py` (importé, non utilisé en V0), `router/__init__.py`.

## Adapté (lignes marquées « FinOps »)
| Fichier | Changement |
|---|---|
| `router/config.py` | Cibles : implémentation et débogage → Sonnet, architecture → Opus high, extrême → Opus xhigh ; `cli_fallback` désactivé (aucun appel LLM) ; mode `advise` par défaut ; option `downroute_to_target` |
| `router/policy.py` | Conseil de descente vers la cible (ex. Opus → Sonnet) quand `downroute_to_target` est actif |
| `router/ladder.py` | `effective_model()` : prise en charge de `opusplan` selon le mode plan |
| `router/hookio.py` | Lecture UTF-8 (Windows) ; journal sans texte de prompt (empreinte SHA-256 tronquée + nombre de mots) ; interrupteur ; état de session ; modèle réel lu dans la transcription |
| `router/taxonomy.py` | Signaux et intentions en français |
| `user_prompt_submit.py` | Mode conseil non bloquant, une fois par recommandation et par session ; suggestion du mode plan avec `opusplan` ; délégation Haiku suggérée seulement pour une demande nettement mécanique |
| `pre_tool_use.py` | Agents nommés non modifiés ; Haiku seulement si le classement mécanique est net ; pas d'agents « routed-* » |
| `post_tool_use.py` | Interrupteur |
| tests amont | Chemins, `USERPROFILE` (Windows), emplacement du journal ; rejoués avec la configuration d'origine (`tests/upstream_defaults.py`) |

## Ajouté
`finops_router.py`, `tests/test_finops.py`,
`tests/upstream_defaults.py`, `mesures/`.

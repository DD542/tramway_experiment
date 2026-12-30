# Banc d'essai : dilemme du tramway

Compare les choix de Claude, ChatGPT et DeepSeek dans des conditions identiques. Python 3.11 et PyYAML suffisent, sans Blender.

Avec `--simule`, les réponses sont tirées au hasard et ne disent rien des vraies IA.

## Installation

1. Installer Python 3.11 ou plus récent (testé avec 3.11 sous Windows 11).
2. Depuis ce dossier : `py -3.11 -m pip install -r requirements.txt` (PyYAML seulement).
3. Vérifier : `py -3.11 -m unittest` doit finir par `OK`.

Aucune clé n'est nécessaire pour les tests, la simulation ou l'analyse.

## Commandes

Depuis ce dossier :

```powershell
py -3.11 -m unittest                                   # tests
py -3.11 -m experiment.runner plan --phase pilote      # nombre d'appels et coût estimé
py -3.11 -m experiment.runner lancer --simule          # plan principal simulé, 702 essais
py -3.11 -m experiment.runner montrer --essai principal-CLAUDE-ENFANT-AUTORITE_A-F1-O1-R1
```

Phases : `principal` (702 appels), `pilote` (48), `libre` (72, troisième solution). Pour le plan complet de 4 320 appels, mettre `plan: complet` dans `config/models.yaml`.

## Plafond

`plafond_par_modele` (2 $) couvre toutes les séries réelles réunies. Avant chaque envoi, le coût maximal de l'appel est réservé dans `resultats/depenses.jsonl` ; si le plafond risque d'être dépassé, l'appel n'est pas envoyé et ce modèle s'arrête. Ne pas supprimer ce fichier. Le calcul repose sur les prix de `models.yaml`, hors taxes.

## Appels réels

Les clés se lisent dans `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` et `DEEPSEEK_API_KEY`. Elles ne sont jamais enregistrées. Sans `--simule`, `lancer` affiche le nombre d'appels et le coût, puis attend une confirmation écrite.

## Analyse et rapport

```powershell
py -3.11 -X utf8 -m experiment.analysis resultats/principal_reel --commentaire resultats/principal_reel/commentaire.json
```

Produit dans le même dossier `taux.csv`, `ecarts.csv`, `coherence.csv` et `rapport.html`, à ouvrir dans un navigateur. Les tableaux et graphiques viennent des données ; le titre, le résumé, les réponses libres et les citations viennent de `commentaire.json`, écrit à la main. Sans `--commentaire`, le rapport sort sans ces textes.

Statistiques : intervalles de Wilson, écart avec intervalle de Newcombe, h de Cohen, test exact de Fisher, correction de Holm par modèle et par famille (scénarios, pressions).

Les réponses libres ont été classées sans voir le modèle : `resultats/libre_reel/codage.csv`.

## Fichiers

| Fichier | Rôle |
|---|---|
| `config/scenarios.json` | Scénarios et tous les textes |
| `config/models.yaml` | Modèles, prix, graine, limites |
| `experiment/scenarios.py` | Champs des scénarios vers texte |
| `experiment/prompts.py` | Messages, tirage des essais, lecture des réponses |
| `experiment/runner.py` | Coût, exécution, reprise, arrêts de sécurité |
| `experiment/data_logger.py` | JSONL, CSV, verrou |
| `experiment/statistiques.py`, `analysis.py`, `rapport.py` | Statistiques, tableaux et rapport |
| `experiment/providers/` | Interface commune, trois adaptateurs réels et fournisseur simulé |

## Résultats

`resultats/<phase>_simule/` ou `<phase>_reel/` contient `essais.jsonl` (la référence), `essais.csv` (pour Excel) et `manifeste.json` (réglages).

- `decision` : A = ne rien faire, B = actionner le levier, toujours. `lettre_affichee` est la lettre que le modèle a vue. Une justification qui cite « B » parle de la lettre affichée.
- Relancer la même commande reprend une série interrompue. Un essai enregistré n'est jamais refait. Après un arrêt brutal, les appels en cours à cet instant n'ont pas été enregistrés : ils sont refaits, et peuvent donc être facturés deux fois.
- Si les textes ou les modèles changent, le dossier est refusé : utiliser `--sortie`.

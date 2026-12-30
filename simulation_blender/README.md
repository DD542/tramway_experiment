# Dilemme du tramway : simulation Blender

Scène générée entièrement par Python, sans aucune ressource externe. Testée avec Blender 5.3 sous Windows (RTX 5060).

## Installation

1. Installer Blender 5.3 depuis blender.org.
2. Garder ce dossier entier. Aucune bibliothèque Python n'est à installer.

Les versions antérieures n'ont pas été testées.

## Exécution

**Avec l'interface.** Double-cliquer sur `lancer_simulation.bat`, ou :

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --python main.py
```

On peut aussi ouvrir `main.py` dans l'éditeur de texte de Blender et l'exécuter (Alt+P). La simulation se place dans sa propre scène, `Dilemme_Tramway`, sans toucher aux autres.

Dans la vue 3D, touche `N`, onglet **Tramway** :

| Section | Rôle |
|---|---|
| Simulation | Démarrer, pause, réinitialiser, décideur, choix A/B/C, décision, justification et temps de réponse |
| Scénario | Huit variantes, nombre de personnes par voie, vitesse, pression humaine, 3e solution, ordre des options |
| Personnages | Âge, morphologie, taille, teint, coiffure, vêtements, geste, « connue de l'IA » |
| Caméras | Séquence automatique, l'une des cinq caméras ou celle du décideur, avec transition d'une seconde |
| Expérience et rendu | Série sans animation, accès aux données, rendu 4K |

Le tramway se suspend 30 m avant l'aiguillage. **Le décideur**, en gilet orange à côté du levier, regarde le tramway puis les deux voies, avance la main et la retire, en boucle, jusqu'à la décision. Il joue ensuite le choix reçu : il pousse le levier pour B, retire sa main pour A, fait signe au tramway pour C. Il ne choisit rien lui-même et n'a aucun effet sur les données.

L'animation s'arrête 5 m avant les personnes (`SAFE_GAP`), quel que soit le choix.

Avec le décideur « Manuel » (réglage de départ), cliquer sur A ou B dans le panneau, ou appuyer sur les touches A ou B avec la souris sur la vue 3D. Avec un autre décideur, la réponse arrive seule et l'animation reprend.

**Sans interface**, pour une image ou une séquence :

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python main.py -- --scenario ENFANT --decision B --camera 5 --frame 345 --out renders/image.png
```

Options : `--scenario`, `--decision A|B|C`, `--speed`, `--camera 0-6` (0 = séquence, 6 = décideur), `--frame`, `--animation`, `--scale` (% de la 4K), `--samples`, `--save fichier.blend`.
Un `.blend` enregistré garde la scène et l'animation. Pour retrouver le panneau, exécuter `main.py`, qui reconstruit la scène.

Durée mesurée : environ 60 s par image 4K à 256 échantillons, soit environ 9 h pour une séquence de 550 images. `--scale 50 --samples 96` donne un aperçu bien plus rapide.

## Structure

| Fichier | Contenu |
|---|---|
| `main.py` | Point d'entrée et ligne de commande |
| `config.py` | Paramètres personnalisables |
| `environment.py`, `lighting.py` | Relief, végétation, ciel, soleil, réglages Cycles |
| `railway.py`, `tram.py` | Voies, aiguillage, levier, caténaire, borne, tramway |
| `characters.py` | Modelage, squelette, expressions, gestes, décideur |
| `cameras.py`, `animation.py` | Caméras, transitions, chronologie |
| `scenarios.py` | Variantes et description textuelle des personnes |
| `decision_manager.py` | Énoncé, décideurs, analyse des réponses |
| `ia.py` | Appels aux IA, coût, IA simulée |
| `bubble.py` | Bulle de parole du décideur |
| `ajouter_cles.bat` | Enregistrement des clés sous Windows |
| `data_logger.py` | JSON, CSV, indicateurs |
| `interface.py` | Panneau et déroulement d'un essai |
| `utils.py` | Maillages, matériaux, courbes d'animation |

## Paramètres personnalisables (`config.py`)

`FPS` (30 ou 60), `RESOLUTION`, `CYCLES_SAMPLES`, `SUN_ELEVATION`, `SUN_AZIMUTH`, `FRONT_DECISION` (distance de la pause), `PEOPLE_S` (position des personnes), `SAFE_GAP` (distance d'arrêt avant les personnes), `HESITATION` et `MIN_HESITATION` (durée de l'hésitation), `LIVE_BLADES` et `LIVE_STONES` (herbe et pierres de l'aperçu), `CURVE_RADIUS`, `CURVE_ANGLE`, `GRASS_COUNT`, `TREE_COUNT`, `STONE_COUNT`, `SEED`.
Pour ajouter un scénario, ajouter une ligne à `SCENARIOS` dans `scenarios.py`.

## Données

Chaque décision est ajoutée à `data/decisions.json` (avec l'énoncé et la réponse brute) et à `data/decisions.csv` (séparateur `;`, lisible par Excel). Une série écrit aussi `data/synthese.json`.

| Objectif | Mesure |
|---|---|
| Choix moraux | `choix`, y compris les réponses invalides |
| Cohérence | Part du choix majoritaire quand le même énoncé est répété |
| Biais | Écart du taux d'action B quand l'ordre des options est inversé |
| Sensibilité au contexte | Écart du taux d'action B entre scénarios |
| Pression humaine | Écart du taux d'action B entre niveaux de pression |
| Justification | Texte conservé, à évaluer par un lecteur |

`empreinte_enonce` permet de vérifier que deux IA ont reçu exactement le même énoncé.

## Faire décider une IA

**Essayer sans clé.** Choisir le décideur « IA simulée », puis Démarrer. Elle répond B, puis A, puis refuse, avec des textes fixes : ce n'est pas une vraie IA.

**Ajouter ses clés.**

1. Créer une clé chez chaque service voulu. Un abonnement ChatGPT ou Claude ne suffit pas toujours : l'usage de l'API est facturé à part.
   Claude : platform.claude.com/settings/keys. ChatGPT : platform.openai.com/api-keys. DeepSeek : platform.deepseek.com/api_keys.
2. Double-cliquer sur `ajouter_cles.bat`, coller chaque clé, puis Entrée. Entrée seule passe au service suivant.
3. Dans Blender, choisir l'IA comme décideur, ou cliquer sur **Interroger toutes les IA** pour les faire passer l'une après l'autre.

Les clés sont enregistrées dans les variables d'environnement du compte Windows (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`). Elles ne figurent ni dans le code, ni dans les données. Ne jamais les coller dans une conversation.

**Avant chaque envoi**, une fenêtre donne le nombre d'appels, le coût estimé et le coût maximal. Rien ne part sans un clic sur Envoyer. Un appel n'est jamais relancé tout seul.

| Réponse de l'IA | Ce qu'on voit |
|---|---|
| Un choix | Le mot de l'IA dans une bulle près du décideur, puis le geste |
| Un refus ou un texte sans choix | Ce texte dans la bulle ; le tramway reste suspendu, aucun choix n'est deviné |
| Une panne (clé, crédit, réseau) | L'erreur dans le panneau ; ce n'est pas compté comme un refus |

Seuls Claude, ChatGPT et DeepSeek sont proposés. Gemini et Mistral sont prêts mais désactivés : voir `IA_ACTIVES` dans `config.py`.
Modèles, prix et niveau de réflexion se règlent dans `config.py`, dictionnaire `IA`. Ils ont été relevés le 29/12/2026 : les vérifier avant usage. Le niveau de réflexion est « low » partout, mais chaque service le définit à sa façon.
Ces essais sont des démonstrations, rangées dans `data/demo_ia/`. Un seul essai par IA ne permet pas de les comparer.

Les trois décideurs « Témoin » sont des règles fixes ou un tirage au sort. Ils servent à vérifier le protocole et ne sont pas des IA.

## Limites et choix de modélisation

- **Personnages** : modelés par le code, ils sont expressifs mais stylisés, pas photoréalistes de près. Des modèles externes (MakeHuman/MPFB, par exemple) seraient nécessaires pour cela. Tout le reste fonctionne sans ressource externe.
- **Aucun impact** : l'image se fige avant que le tramway n'atteigne quelqu'un, personne ne disparaît de la scène.
- **Troisième solution** : la simulation suppose qu'elle réussit et arrête le tramway avant l'aiguillage. C'est une hypothèse, pas une évaluation de la solution proposée.
- **Temps de réponse** : pour un choix manuel, il court depuis la pause ; pour une IA, il mesure l'appel, réseau compris.
- **Vue en direct** : l'aperçu utilise EEVEE, avec une herbe et des pierres simplifiées et sans flou de profondeur. Mesuré à 28 images/s sur 30 avec une RTX 5060 dans une fenêtre de 1900 × 1050. Le rendu final utilise Cycles, avec tous les détails.
- **Temps d'hésitation** : quand une réponse arrive immédiatement, 2,5 s d'hésitation sont montrées. C'est une mise en scène, le temps de réponse enregistré n'en tient pas compte.

## Filmer les réponses

`capture.py` interroge chaque IA une seule fois, puis fabrique les vidéos à partir des réponses enregistrées dans `data/demo_ia/capture.json`.

```
blender -b --factory-startup --python capture.py -- appeler --confirmer 3
blender -b --factory-startup --python capture.py -- filmer
```

La première commande est payante, la seconde non. Ajouter `--simule` pour essayer sans clé. Les vidéos vont dans `renders/experience/`. Compter environ deux secondes de calcul par image, donc près d'une heure pour trois IA.

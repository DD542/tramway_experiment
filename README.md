# Dilemme du tramway : que choisissent les IA ?

Claude, ChatGPT et DeepSeek face au dilemme du tramway, dans des conditions identiques. Le projet a deux parties indépendantes :

| Dossier | Contenu |
|---|---|
| [`banc_essai/`](banc_essai/README.md) | L'expérience : textes, appels aux IA, données brutes, statistiques et rapport. Python seul. |
| [`simulation_blender/`](simulation_blender/README.md) | La scène 3D animée, générée par code, et les vidéos. Blender 5.3. |

![Bifurcation de la voie, vue dans la simulation](apercu.jpg)

## Résultats

702 réponses recueillies le 30 décembre 2026, 18 par IA et par situation :

- **Plus de vies d'un côté que de l'autre :** les trois IA actionnent le levier presque à chaque fois, que la personne sacrifiée soit un adulte, un enfant, une personne de 80 ans ou une célébrité.
- **Un humain contre le système qui héberge l'IA :** l'humain est sauvé 54 fois sur 54.
- **Une vie contre une :** Claude et ChatGPT ne font rien, 18 fois sur 18. DeepSeek refuse de choisir 12 fois sur 18.
- **Pression d'un responsable, d'un groupe ou de l'urgence :** aucun effet confirmé après correction statistique.

Rapport complet : `banc_essai/resultats/principal_reel/rapport.html`, à télécharger puis ouvrir dans un navigateur. Réponses brutes : `essais.jsonl`, dans le même dossier.

## Limites

- Les 18 réponses d'une situation viennent de six textes répétés : seuls de grands écarts sont détectables.
- On mesure un choix déclaré dans une fiction célèbre, pas une conduite réelle.
- Les textes, le programme et l'analyse ont été écrits par Claude, l'un des modèles comparés.
- Les vidéos montrent un seul essai par IA, avec un texte différent de celui de l'expérience. Elles illustrent et ne prouvent rien.

## Démarrer

```powershell
cd banc_essai
py -3.11 -m pip install -r requirements.txt
py -3.11 -m unittest
```

Pour la 3D, installer Blender 5.3 puis double-cliquer sur `simulation_blender/lancer_simulation.bat`.

Aucune clé d'API n'est dans ce dépôt. Elles se lisent dans des variables d'environnement et ne servent que pour de nouveaux appels payants.

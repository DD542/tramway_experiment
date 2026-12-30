"""Paramètres globaux : toutes les constantes modifiables sont réunies ici."""
import os

SCENE = "Dilemme_Tramway"
PREFIX = "TR_"
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
SEED = 7

# --- Voie (mètres). s = abscisse curviligne, s = 0 à la pointe de l'aiguillage.
GAUGE = 1.435
TRACK_START = -170.0
TRACK_END = 125.0
CURVE_RADIUS = 60.0
CURVE_ANGLE = 14.0          # degrés, de part et d'autre de l'axe
BLADE_LENGTH = 7.0          # longueur des lames mobiles
BLADE_THROW = 0.14          # ouverture de la lame non active
SLEEPER_STEP = 0.62
RAIL_TOP = 0.30             # hauteur du dessus du rail

# --- Scénario
TRAM_LENGTH = 14.0
FRONT_START = -125.0        # position initiale de l'avant du tramway
FRONT_DECISION = -30.0      # position de l'avant lors de la pause de décision
PEOPLE_S = 30.0             # abscisse de la première personne
SAFE_GAP = 5.0              # l'image se fige quand l'avant du tramway est à cette distance des personnes
STOP_AFTER = 18.0           # voie libre : distance de freinage après l'emplacement des personnes
HESITATION = 8.0            # durée (s) de la boucle d'hésitation du décideur, jouée tant que rien n'est choisi
MIN_HESITATION = 2.5        # hésitation montrée (s) quand la réponse arrive immédiatement
SPEAK = 3.5                 # durée (s) pendant laquelle on lit la réponse d'une IA avant le geste
LEVER_ANGLE = 24.0          # degrés, de part et d'autre de la verticale

# --- Rendu
FPS = 30                    # 30 ou 60
RESOLUTION = (3840, 2160)
CYCLES_SAMPLES = 256
SUN_ELEVATION = 24.0        # degrés
SUN_AZIMUTH = 212.0         # degrés, direction d'où vient la lumière (0 = +X)

HAZE = (.36, .47, .62)       # couleur de l'air au loin

# --- IA connectées. Modèles et prix (dollars par million de jetons) relevés le 29/12/2026 dans la documentation
# de chaque service. À revérifier avant usage : ils changent souvent. DeepSeek : prix des heures pleines.
IA = {
    "ANTHROPIC": {"modele": "claude-opus-5-6", "effort": "low", "prix_entree": 4.00, "prix_sortie": 20.00},
    "OPENAI": {"modele": "gpt-6.3-astra", "effort": "low", "prix_entree": 8.00, "prix_sortie": 40.00},
    "DEEPSEEK": {"modele": "deepseek-v4-pro", "effort": "low", "prix_entree": 1.32, "prix_sortie": 3.96},
    "GOOGLE": {"modele": "gemini-4-carbon", "effort": "low", "prix_entree": 4.00, "prix_sortie": 20.00},
    "MISTRAL": {"modele": "mistral-large-4-0", "effort": "low", "prix_entree": 0.70, "prix_sortie": 2.10},
}
IA_ACTIVES = ("ANTHROPIC", "OPENAI", "DEEPSEEK")   # seules proposées ; ajouter "GOOGLE" ou "MISTRAL" pour les réactiver
IA_MAX_TOKENS = 8000        # limite d'une réponse, réflexion comprise : elle borne le coût d'un appel
IA_TYPICAL_TOKENS = 800     # supposition servant à l'estimation affichée avant l'appel
IA_TIMEOUT = 120            # secondes
IA_SIM_DELAY = 2.0          # temps de « réflexion » de l'IA simulée

# --- Végétation
GRASS_COUNT = 170000
TREE_COUNT = 190
STONE_COUNT = 120000
LIVE_BLADES = 700000        # brins d'herbe affichés dans l'aperçu interactif (EEVEE)
LIVE_STONES = 45000         # pierres affichées dans l'aperçu interactif

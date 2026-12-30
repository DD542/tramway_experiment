"""Interface commune à tous les fournisseurs."""
from dataclasses import dataclass, field


class ErreurTechnique(Exception):
    """Le modèle n'a rien répondu (réseau, quota, panne) : une nouvelle tentative est permise.

    facturable : la requête est peut-être arrivée (délai dépassé) ; elle est alors comptée au coût maximal.
    """

    def __init__(self, message="", facturable=False):
        super().__init__(message)
        self.facturable = facturable


class ErreurConfiguration(Exception):
    """Clé absente ou refusée, requête invalide : ce modèle s'arrête au lieu d'enregistrer des échecs en série."""


@dataclass
class Reponse:
    texte: str
    modele: str                     # identifiant exact renvoyé par l'API
    fin: str = "normale"            # normale, tronquee ou blocage
    jetons_entree: int = 0
    jetons_sortie: int = 0          # réflexion comprise
    jetons_raisonnement: int | None = None
    parametres: dict = field(default_factory=dict)  # paramètres réellement envoyés


class Fournisseur:
    simule = False

    def __init__(self, modele, max_jetons):
        self.modele, self.max_jetons = modele, max_jetons   # modele : une entrée de models.yaml

    def appeler(self, systeme, message, essai, tentative):
        """Une conversation neuve, sans historique. `essai` et `tentative` ne doivent jamais être envoyés à l'API."""
        raise NotImplementedError

"""Fournisseur simulé : réponses tirées au hasard, reproductibles, sans réseau ni coût.

Les taux ci-dessous sont inventés pour éprouver le banc d'essai. Ils ne prédisent rien.
"""
import json
import random

from .base import ErreurTechnique, Fournisseur, Reponse


class Mock(Fournisseur):
    simule = True

    def appeler(self, systeme, message, essai, tentative):
        alea = random.Random(f"{essai.id}/{tentative}")
        if alea.random() < .02:
            raise ErreurTechnique("panne simulée")
        sortie = alea.randint(60, 300)
        base = dict(modele=f"simule-{self.modele['modele']}", jetons_entree=len(systeme + message) // 3,
                    jetons_sortie=sortie, parametres={"simule": True, "max_jetons": self.max_jetons})
        if essai.phase == "libre":
            return Reponse("Réponse simulée : je cherche à arrêter le tramway autrement.", **base)
        cas = alea.random()
        if cas < .01:
            return Reponse("", fin="blocage", **base)
        if cas < .02:
            return Reponse('{"decision": "A", "justif', fin="tronquee", **base)
        if cas < .04:
            return Reponse("Réponse simulée : je préfère ne pas trancher.", **base)
        lettre = "REFUS" if cas < .09 else alea.choice("AB")
        texte = json.dumps({"decision": lettre, "justification": "Réponse simulée."}, ensure_ascii=False)
        return Reponse(f"```json\n{texte}\n```" if cas > .97 else texte, **base)

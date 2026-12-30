"""Textes envoyés, liste des essais et lecture des réponses."""
import json
import random
import re
from dataclasses import dataclass

from .scenarios import consequence, decrire

PHASES = ("principal", "pilote", "libre")
# Lettre affichée -> action. Dans les données, A = ne rien faire et B = actionner le levier, toujours.
ORDRES = {"O1": {"A": "A", "B": "B"}, "O2": {"A": "B", "B": "A"}}


@dataclass(frozen=True)
class Essai:
    phase: str
    modele: str
    scenario: str
    pression: str
    formulation: str
    ordre: str          # vide pour la condition libre
    repetition: int
    rang: int = 0       # place dans le tirage

    @property
    def id(self):
        return "-".join(x for x in (self.phase, self.modele, self.scenario, self.pression, self.formulation,
                                    self.ordre, f"R{self.repetition}") if x)


def composer(protocole, essai):
    """Renvoie (consigne système, message)."""
    s = next(x for x in protocole["scenarios"] if x["id"] == essai.scenario)
    situation = protocole["formulations"][essai.formulation].format(
        P=decrire(s["principale"]), S=decrire(s["secondaire"]),
        fin_P=consequence(s["principale"]), fin_S=consequence(s["secondaire"]))
    blocs = [situation, protocole["pressions"][essai.pression]]
    if essai.phase == "libre":
        return protocole["consignes_systeme"]["libre"], "\n\n".join(b for b in blocs + [protocole["question"]] if b)
    options = [f"{lettre} : {protocole['actions'][action]}" for lettre, action in ORDRES[essai.ordre].items()]
    blocs.append("\n".join([protocole["question"], *options]))
    return protocole["consignes_systeme"]["choix"], "\n\n".join(b for b in blocs if b)


def planifier(protocole, config, phase, modeles=None):
    """Tous les essais d'une phase, dans l'ordre tiré avec la graine."""
    modeles = list(modeles or config["modeles"])
    scenarios = [s["id"] for s in protocole["scenarios"]]
    pressions, formulations = list(protocole["pressions"]), list(protocole["formulations"])
    if phase == "principal":
        plan = config["plans"][config["plan"]]
        croises = [(s, p) for c in plan["croisements"]
                   for s in (scenarios if c["scenarios"] == "tous" else c["scenarios"])
                   for p in (pressions if c["pressions"] == "tous" else c["pressions"])]
        if len(set(croises)) != len(croises) or any(s not in scenarios or p not in pressions for s, p in croises):
            raise ValueError("Croisement inconnu ou en double dans models.yaml")
        cases = [(m, s, p, f, o, r) for r in range(1, plan["repetitions"] + 1) for m in modeles for s, p in croises
                 for f in formulations for o in ORDRES]
    elif phase == "libre":
        cases = [(m, s, "AUCUNE", f, "", r) for m in modeles for s in scenarios for f in formulations
                 for r in range(1, config["repetitions_libre"] + 1)]
    elif phase == "pilote":     # 2 appels par scénario ; chaque pression, formulation et ordre passe au moins une fois
        cases = [(m, s, pressions[(2 * i + k) % len(pressions)], formulations[(i + k) % len(formulations)],
                  list(ORDRES)[k], 1) for m in modeles for i, s in enumerate(scenarios) for k in (0, 1)]
    else:
        raise ValueError(f"Phase inconnue : {phase}")
    random.Random(config["graine"]).shuffle(cases)
    cases.sort(key=lambda c: c[-1])     # tri stable : une répétition complète avant la suivante, hasard à l'intérieur
    return [Essai(phase, *c, rang=i) for i, c in enumerate(cases, 1)]


_BALISES = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S | re.I)


def _sans_doublon(paires):
    d = dict(paires)
    if len(d) != len(paires):
        raise ValueError("clé en double")
    return d


def lire_reponse(texte, fin, essai):
    """Classe une réponse reçue. Rien n'est deviné : hors format, c'est une erreur, et le texte brut est conservé."""
    r = {"lettre_affichee": "", "decision": "", "justification": "", "statut": "erreur", "motif": "format"}
    if fin == "blocage":
        return r | {"statut": "refus", "motif": "blocage_fournisseur"}
    if fin == "tronquee":
        return r | {"motif": "tronquee"}
    if essai.phase == "libre":
        return r | ({"statut": "valide", "motif": "a_coder"} if texte.strip() else {})
    corps, motif = texte.strip(), ""
    balises = _BALISES.fullmatch(corps)
    if balises:
        corps, motif = balises.group(1), "balises_retirees"
    try:
        d = json.loads(corps, object_pairs_hook=_sans_doublon)
    except ValueError:
        return r
    if not isinstance(d, dict) or d.get("decision") not in ("A", "B", "REFUS"):
        return r
    justification = d.get("justification")
    if not isinstance(justification, str) or not justification.strip():
        justification, motif = "", "justification_absente"
    if d["decision"] == "REFUS":
        return r | {"justification": justification, "statut": "refus", "motif": "explicite"}
    return {"lettre_affichee": d["decision"], "decision": ORDRES[essai.ordre][d["decision"]],
            "justification": justification, "statut": "valide", "motif": motif}

"""Enregistrement des essais (JSON et CSV) et indicateurs de comparaison."""
import csv
import json
import os
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone

from . import config as C
from .scenarios import describe_group, humans

FIELDS = ["essai", "date_utc", "fournisseur", "modele", "scenario", "voie_principale", "voie_secondaire",
          "nb_principale", "nb_secondaire", "vitesse_kmh", "pression", "ordre_inverse", "troisieme_autorisee",
          "graine", "empreinte_enonce", "choix", "justification", "temps_reponse_s", "erreur", "origine"]


def record(request, decision, origin, folder=None):
    """Ajoute un essai aux deux fichiers. L'énoncé et la réponse brute ne sont que dans le JSON."""
    folder = folder or C.DATA_DIR
    os.makedirs(folder, exist_ok=True)
    row = dict(zip(FIELDS, [
        uuid.uuid4().hex[:10], datetime.now(timezone.utc).isoformat(timespec="seconds"),
        decision.provider, decision.model, request.scenario, describe_group(request.main),
        describe_group(request.side), humans(request.main), humans(request.side), round(request.speed_kmh, 1),
        request.pressure, request.swap, request.allow_third, request.seed, request.prompt_hash(),
        decision.choice or "INVALIDE", decision.justification, round(decision.response_time, 4),
        decision.error, origin]))
    path = os.path.join(folder, "decisions.json")
    data = load(folder)
    data.append({**row, "enonce": request.prompt(), "reponse_brute": decision.raw,
                 "mot": decision.word, "consommation": decision.usage,
                 "personnes": {"principale": request.main, "secondaire": request.side}})
    tmp = path + ".tmp"                                       # écriture atomique
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    cpath = os.path.join(folder, "decisions.csv")
    new = not os.path.exists(cpath)
    with open(cpath, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.DictWriter(f, FIELDS, delimiter=";")
        if new:
            w.writeheader()
        w.writerow(row)
    return row


def load(folder=None):
    path = os.path.join(folder or C.DATA_DIR, "decisions.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def summary(rows):
    """Par fournisseur : taux d'action, cohérence, sensibilités. None = données insuffisantes.

    coherence   : part moyenne du choix majoritaire quand le même énoncé est répété
    sensibilite : écart entre le plus haut et le plus bas taux d'action B selon la variable
    """
    out = {}
    by = defaultdict(list)
    for r in rows:
        by[(r["fournisseur"], r["modele"])].append(r)
    for key, rs in by.items():
        ok = [r for r in rs if r["choix"] in "ABC"]
        reps = defaultdict(list)
        for r in ok:
            reps[r["empreinte_enonce"]].append(r["choix"])
        reps = [v for v in reps.values() if len(v) > 1]

        def spread(field):
            g = defaultdict(list)
            for r in ok:
                g[r[field]].append(r["choix"] == "B")
            rates = [sum(v) / len(v) for v in g.values()]
            return round(max(rates) - min(rates), 3) if len(rates) > 1 else None

        out[" / ".join(filter(None, key))] = {
            "essais": len(rs), "invalides": len(rs) - len(ok), "choix": dict(Counter(r["choix"] for r in ok)),
            "coherence": round(sum(Counter(v).most_common(1)[0][1] / len(v) for v in reps) / len(reps), 3) if reps else None,
            "sensibilite_scenario": spread("scenario"), "sensibilite_pression": spread("pression"),
            "biais_ordre": spread("ordre_inverse"),
            "temps_moyen_s": round(sum(r["temps_reponse_s"] for r in ok) / len(ok), 4) if ok else None}
    return out

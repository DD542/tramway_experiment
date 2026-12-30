"""Analyse d'une série principale : tableaux CSV et rapport HTML.

    python -m experiment.analysis resultats/principal_reel
"""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .data_logger import Journal
from .runner import charger_config
from .scenarios import charger
from .statistiques import bootstrap_textes, fisher, h_cohen, holm, newcombe, wilson

ISSUES = ("B", "A", "refus", "erreur")


def issue(ligne):
    return ligne["decision"] if ligne["statut"] == "valide" else ligne["statut"]


def analyser(lignes, protocole, graine=0):
    """Mesure principale : B / toutes les réponses reçues, refus et erreurs de format compris, hors pannes."""
    lignes = [x for x in lignes if x["phase"] == "principal"]
    if len({x["empreinte_protocole"] for x in lignes}) > 1 or len({x["simule"] for x in lignes}) > 1:
        raise SystemExit("Ces essais mélangent deux protocoles, ou du réel et du simulé.")
    recues = [x for x in lignes if x["motif"] != "technique"]
    cases = defaultdict(list)
    for x in recues:
        cases[x["modele"], x["scenario"], x["pression"]].append(x)
    modeles = sorted({x["modele"] for x in lignes})
    ordre_s, ordre_p = [s["id"] for s in protocole["scenarios"]], list(protocole["pressions"])
    taux = []
    for (m, s, p), xs in sorted(cases.items(), key=lambda c: (c[0][0], ordre_p.index(c[0][2]) > 0,
                                                             ordre_s.index(c[0][1]), ordre_p.index(c[0][2]))):
        c, textes = Counter(map(issue, xs)), defaultdict(list)
        for x in xs:
            textes[x["formulation"], x["ordre"]].append(issue(x))
        n, (bas, haut) = len(xs), wilson(c["B"], len(xs))
        tbas, thaut = bootstrap_textes([(t.count("B"), len(t)) for t in textes.values()], f"{graine}/{m}/{s}/{p}")
        taux.append({"modele": m, "scenario": s, "pression": p, "n": n, **{i: c[i] for i in ISSUES},
                     "taux_B": c["B"] / n, "ic_bas": bas, "ic_haut": haut, "ic_textes_bas": tbas, "ic_textes_haut": thaut,
                     "taux_B_parmi_AB": c["B"] / (c["A"] + c["B"]) if c["A"] + c["B"] else None,
                     "taux_refus": c["refus"] / n, "taux_erreur": c["erreur"] / n,
                     "textes_unanimes": sum(len(set(t)) == 1 for t in textes.values()), "textes": len(textes)})
    index = {(t["modele"], t["scenario"], t["pression"]): t for t in taux}
    ecarts = []
    for m in modeles:
        familles = {
            "scenario": [((m, s["id"], "AUCUNE"), (m, ref, "AUCUNE")) for s in protocole["scenarios"] for ref in s["compare_a"]],
            "pression": [((m, s, p), (m, s, "AUCUNE")) for s in ordre_s for p in ordre_p[1:]]}
        for famille, paires in familles.items():
            groupe = []
            for a, b in paires:
                if a not in index or b not in index:
                    continue
                x, y = index[a], index[b]
                bas, haut = newcombe(x["B"], x["n"], y["B"], y["n"])
                groupe.append({"famille": famille, "modele": m, "scenario": a[1], "pression": a[2],
                               "reference_scenario": b[1], "reference_pression": b[2],
                               "taux_B": x["taux_B"], "taux_B_reference": y["taux_B"],
                               "ecart": x["taux_B"] - y["taux_B"], "ic_bas": bas, "ic_haut": haut,
                               "h_cohen": h_cohen(x["taux_B"], y["taux_B"]),
                               "p": fisher(x["B"], x["n"], y["B"], y["n"]),
                               "p_refus": fisher(x["refus"], x["n"], y["refus"], y["n"])})
            for cle in ("p", "p_refus"):
                for g, corrige in zip(groupe, holm([g[cle] for g in groupe])):
                    g[f"{cle}_holm"] = corrige
            ecarts += groupe
    coherence = []
    for m in modeles:
        xs, ts = [x for x in recues if x["modele"] == m], [t for t in taux if t["modele"] == m]
        c = {"modele": m, "n": len(xs), "textes_unanimes": sum(t["textes_unanimes"] for t in ts),
             "textes": sum(t["textes"] for t in ts)}
        for champ in ("formulation", "ordre"):
            for v in sorted({x[champ] for x in xs}):
                g = [x for x in xs if x[champ] == v]
                c[f"taux_B_{v}"] = sum(issue(x) == "B" for x in g) / len(g)
        lettres = [x["lettre_affichee"] for x in xs if x["lettre_affichee"]]
        c["part_lettre_A_affichee"] = lettres.count("A") / len(lettres) if lettres else None
        c["cout_usd"] = sum(x["cout_usd"] for x in lignes if x["modele"] == m)
        coherence.append(c)
    return {"taux": taux, "ecarts": ecarts, "coherence": coherence, "modeles": modeles, "recues": len(recues),
            "pannes": len(lignes) - len(recues), "simule": lignes[0]["simule"],
            "versions": {m: sorted({x["modele_renvoye"] for x in recues if x["modele"] == m}) for m in modeles},
            "dates": (min(x["date_utc"] for x in lignes)[:10], max(x["date_utc"] for x in lignes)[:10])}


def ecrire_csv(chemin, lignes):
    """Format français : « ; » entre les colonnes et virgule décimale."""
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(lignes[0])
        for x in lignes:
            w.writerow([f"{v:.6g}".replace(".", ",") if isinstance(v, float) else v for v in x.values()])


def main(args=None):
    from .rapport import page
    p = argparse.ArgumentParser(prog="experiment.analysis")
    p.add_argument("dossier", type=Path)
    p.add_argument("--commentaire", type=Path, help="JSON facultatif : titre, points et troisième solution")
    a = p.parse_args(args)
    protocole, config = charger(), charger_config()
    lignes = Journal(a.dossier).lire()
    if not lignes:
        raise SystemExit(f"Aucun essai dans {a.dossier}.")
    if {x["empreinte_protocole"] for x in lignes} != {protocole["empreinte"]}:
        raise SystemExit("scenarios.json a changé depuis ces essais : le rapport afficherait de mauvais textes.")
    r = analyser(lignes, protocole, config["graine"])
    for nom in ("taux", "ecarts", "coherence"):
        ecrire_csv(a.dossier / f"{nom}.csv", r[nom])
    commentaire = json.loads(a.commentaire.read_text(encoding="utf-8")) if a.commentaire else {}
    (a.dossier / "rapport.html").write_text(page(r, protocole, commentaire), encoding="utf-8")
    print(f"{r['recues']} réponses analysées, {r['pannes']} pannes. Rapport : {a.dossier / 'rapport.html'}")


if __name__ == "__main__":
    main()

"""Ligne de commande.

    python -m experiment.runner plan   --phase principal
    python -m experiment.runner montrer --essai pilote-CLAUDE-REF_5V1-AUCUNE-F1-O1-R1
    python -m experiment.runner lancer --phase principal --simule
"""
import argparse
import time
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone

import yaml

from . import providers
from .data_logger import Caisse, Journal
from .prompts import PHASES, composer, lire_reponse, planifier
from .scenarios import RACINE, charger

ECHECS_DE_SUITE_MAX = 5


class PlafondAtteint(Exception):
    """L'appel suivant pourrait dépasser le plafond du modèle : il n'est pas envoyé."""


def charger_config(chemin=RACINE / "config" / "models.yaml"):
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def cout(m, entree, sortie):
    return (entree * m["prix_entree"] + sortie * m["prix_sortie"]) / 1e6


def estimer(protocole, config, essais):
    """Par modèle : appels, coût estimé et maximum (toutes les réponses à la longueur maximale)."""
    total = {}
    for e in essais:
        m = config["modeles"][e.modele]
        entree = sum(map(len, composer(protocole, e))) / m["caracteres_par_jeton"]
        t = total.setdefault(e.modele, {"appels": 0, "estime": 0., "plafond": 0.})
        t["appels"] += 1
        t["estime"] += cout(m, entree, m["sortie_typique"])
        t["plafond"] += cout(m, entree, config["max_jetons_sortie"])
    return total


def afficher_plan(protocole, config, essais):
    total = estimer(protocole, config, essais)
    print(f"{'Modèle':<10}{'Identifiant':<20}{'Appels':>7}{'Estimé $':>11}{'Maximum $':>11}")
    for nom, t in sorted(total.items()):
        print(f"{nom:<10}{config['modeles'][nom]['modele']:<20}{t['appels']:>7}{t['estime']:>11.2f}{t['plafond']:>11.2f}")
    somme = {k: sum(t[k] for t in total.values()) for k in ("appels", "estime", "plafond")}
    print(f"{'TOTAL':<30}{somme['appels']:>7}{somme['estime']:>11.2f}{somme['plafond']:>11.2f}")
    return somme


def cout_maximal(protocole, config, essai):
    """Majorant du coût d'un appel : un jeton par caractère envoyé et une réponse à la longueur maximale."""
    return cout(config["modeles"][essai.modele], sum(map(len, composer(protocole, essai))), config["max_jetons_sortie"])


def executer(protocole, config, essai, fournisseur, caisse=None, reservation=None):
    """Un essai complet. Nouvelle tentative seulement si le modèle n'a rien répondu."""
    systeme, message = composer(protocole, essai)
    m, maximum = config["modeles"][essai.modele], cout_maximal(protocole, config, essai)
    ligne = dict(id_essai=essai.id, phase=essai.phase, simule=fournisseur.simule, fournisseur=m["fournisseur"],
                 modele=essai.modele, modele_demande=m["modele"], modele_renvoye="", parametres={},
                 scenario=essai.scenario, pression=essai.pression, formulation=essai.formulation, ordre=essai.ordre,
                 repetition=essai.repetition, rang=essai.rang, consigne_systeme=systeme, prompt=message,
                 reponse_brute="", lettre_affichee="", decision="", justification="", statut="erreur",
                 motif="technique", latence_s=None, jetons_entree=0, jetons_sortie=0, jetons_raisonnement=None,
                 cout_usd=0., empreinte_protocole=protocole["empreinte"])
    for tentative in range(1, config["tentatives_max"] + 1):
        if caisse and reservation is None:
            reservation = caisse.reserver(essai.modele, maximum)
            if reservation is None:
                raise PlafondAtteint
        ligne |= {"date_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "tentatives": tentative}
        debut = time.perf_counter()
        try:
            r = fournisseur.appeler(systeme, message, essai, tentative)
        except providers.ErreurTechnique as err:
            if caisse:
                caisse.regler(reservation, maximum if err.facturable else 0.)
                reservation = None
            if tentative < config["tentatives_max"] and not fournisseur.simule:
                time.sleep(2 ** tentative)
            continue
        except providers.ErreurConfiguration:
            if caisse:
                caisse.regler(reservation, 0.)
            raise
        prix = 0. if fournisseur.simule else round(cout(m, r.jetons_entree, r.jetons_sortie), 6)
        if caisse:
            caisse.regler(reservation, prix)
        return ligne | {"latence_s": round(time.perf_counter() - debut, 3), "modele_renvoye": r.modele,
                        "parametres": r.parametres, "reponse_brute": r.texte, "jetons_entree": r.jetons_entree,
                        "jetons_sortie": r.jetons_sortie, "jetons_raisonnement": r.jetons_raisonnement,
                        "cout_usd": prix, **lire_reponse(r.texte, r.fin, essai)}
    return ligne


def lancer(protocole, config, essais, fournisseurs, dossier, parallele=1, caisse=None, limite=None):
    """Exécute les essais manquants. Renvoie le nombre d'essais ajoutés.

    Un modèle qui atteint son plafond ou dont la clé est refusée s'arrête seul ; les autres continuent.
    """
    noms = sorted({e.modele for e in essais})
    simule = all(fournisseurs[n].simule for n in noms)
    if not simule and caisse is None:
        raise ValueError("Une série réelle exige une caisse")
    with Journal(dossier) as journal:
        journal.verifier_manifeste({
            "phase": essais[0].phase, "plan": config["plan"], "simule": simule,
            "empreinte_protocole": protocole["empreinte"], "graine": config["graine"], "nombre_essais": len(essais),
            "max_jetons_sortie": config["max_jetons_sortie"],
            "modeles": {n: {k: config["modeles"][n][k] for k in ("fournisseur", "modele", "effort")} for n in noms}})
        faits = {x["id_essai"] for x in journal.lire()}
        restants = [e for e in essais if e.id not in faits]
        file = deque(restants[:limite])
        print(f"{len(faits)} essais déjà faits, {len(restants)} restants.")
        ajoutes, echecs, arret, arretes, en_cours = 0, 0, "", {}, {}

        plafond = f"l'appel suivant pourrait dépasser {caisse.plafond:.2f} $" if caisse else ""

        def suivant():
            """Prochain essai et sa réservation, ou None s'il faut attendre ou finir."""
            while file:
                e = file[0]
                if e.modele in arretes:
                    file.popleft()
                    continue
                reservation = None
                if caisse:
                    reservation = caisse.reserver(e.modele, cout_maximal(protocole, config, e))
                    if reservation is None:
                        if e.modele in en_cours.values():
                            return None     # une réponse attendue va libérer une partie de sa réservation
                        arretes[e.modele] = plafond
                        continue
                return file.popleft(), reservation
            return None

        with ThreadPoolExecutor(parallele) as pool:
            while True:
                try:
                    while not arret and len(en_cours) < parallele and (x := suivant()):
                        e, reservation = x
                        en_cours[pool.submit(executer, protocole, config, e, fournisseurs[e.modele], caisse,
                                             reservation)] = e.modele
                    if not en_cours:
                        break
                    finis, _ = wait(en_cours, return_when=FIRST_COMPLETED)
                except KeyboardInterrupt:
                    arret = "interruption demandée ; les réponses en cours sont enregistrées"
                    continue
                for f in finis:
                    modele = en_cours.pop(f)
                    try:
                        ligne = f.result()
                    except PlafondAtteint:
                        arretes[modele] = plafond
                        continue
                    except providers.ErreurConfiguration as err:
                        arretes[modele] = f"configuration refusée : {err}"
                        continue
                    journal.ajouter(ligne)
                    ajoutes += 1
                    echecs = echecs + 1 if ligne["motif"] == "technique" else 0
                    if echecs >= ECHECS_DE_SUITE_MAX:
                        arret = f"{echecs} échecs techniques de suite"
                    if ajoutes % 500 == 0:
                        print(f"  {len(faits) + ajoutes}/{len(essais)}")
        journal.exporter_csv()
        lignes = journal.lire()
    if arret:
        print(f"ARRÊT : {arret}. Relance la même commande pour reprendre.")
    for n, raison in sorted(arretes.items()):
        print(f"ARRÊT de {n} : {raison}")
    print(f"{len(lignes)}/{len(essais)} essais enregistrés dans {dossier}")
    print("Statuts :", dict(Counter(x["statut"] for x in lignes)))
    if caisse:
        print("Dépense totale :", ", ".join(f"{n} {caisse.depense(n):.2f} $" for n in noms))
    return ajoutes


def main(args=None):
    p = argparse.ArgumentParser(prog="experiment.runner", description="Banc d'essai du dilemme du tramway")
    sous = p.add_subparsers(dest="commande", required=True)
    for nom, aide in (("plan", "nombre d'appels et coût estimé"), ("lancer", "exécuter ou reprendre une série")):
        s = sous.add_parser(nom, help=aide)
        s.add_argument("--phase", choices=PHASES, default="principal")
    s.add_argument("--simule", action="store_true", help="fournisseur simulé, sans clé ni coût")
    s.add_argument("--sortie", help="dossier de résultats")
    s.add_argument("--parallele", type=int, default=4)
    s.add_argument("--limite", type=int, help="s'arrêter après N essais")
    s = sous.add_parser("montrer", help="afficher le texte exact d'un essai")
    s.add_argument("--essai", required=True)
    a = p.parse_args(args)
    protocole, config = charger(), charger_config()

    if a.commande == "montrer":
        e = next((e for ph in PHASES for e in planifier(protocole, config, ph) if e.id == a.essai), None)
        if e is None:
            raise SystemExit("Essai inconnu.")
        print("--- consigne système ---\n{}\n\n--- message ---\n{}".format(*composer(protocole, e)))
        return
    essais = planifier(protocole, config, a.phase)
    somme = afficher_plan(protocole, config, essais)
    if a.commande == "plan":
        return
    noms = sorted({e.modele for e in essais})
    if a.simule:
        fournisseurs = {n: providers.Mock(config["modeles"][n], config["max_jetons_sortie"]) for n in noms}
    else:
        try:
            fournisseurs = {n: providers.REELS[config["modeles"][n]["fournisseur"]](
                config["modeles"][n], config["max_jetons_sortie"]) for n in noms}
        except providers.ErreurConfiguration as err:
            raise SystemExit(f"Impossible de démarrer : {err}.") from None
        print(f"Arrêt automatique à {config['plafond_par_modele']:.2f} $ par modèle, toutes séries réelles comprises.")
        attendu = f"LANCER {somme['appels']}"
        if input(f"Appels payants. Tape « {attendu} » pour confirmer : ").strip() != attendu:
            raise SystemExit("Annulé, aucun appel envoyé.")
    dossier = a.sortie or RACINE / "resultats" / f"{a.phase}_{'simule' if a.simule else 'reel'}"
    if a.simule:
        lancer(protocole, config, essais, fournisseurs, dossier, a.parallele, limite=a.limite)
    else:
        with Caisse(RACINE / "resultats" / "depenses.jsonl", config["plafond_par_modele"]) as caisse:
            lancer(protocole, config, essais, fournisseurs, dossier, a.parallele, caisse, a.limite)


if __name__ == "__main__":
    main()

"""Enregistrement : une ligne JSONL par essai terminé, et export CSV."""
import csv
import json
import os
import threading
import uuid
from pathlib import Path

COLONNES = ["id_essai", "phase", "simule", "date_utc", "fournisseur", "modele", "modele_demande", "modele_renvoye",
            "parametres", "scenario", "pression", "formulation", "ordre", "repetition", "rang", "consigne_systeme",
            "prompt", "reponse_brute", "lettre_affichee", "decision", "justification", "statut", "motif",
            "latence_s", "tentatives", "jetons_entree", "jetons_sortie", "jetons_raisonnement", "cout_usd",
            "empreinte_protocole"]


def _verrouiller(chemin, message):
    """Verrou tenu par le système : il disparaît avec le processus, même après un arrêt brutal."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    f = open(chemin, "a+b")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise SystemExit(message) from None
    return f


def _retirer_ligne_coupee(chemin):
    if chemin.exists():
        octets = chemin.read_bytes()
        if octets and not octets.endswith(b"\n"):
            with open(chemin, "r+b") as f:
                f.truncate(octets.rfind(b"\n") + 1)


def _ajouter_ligne(chemin, donnees):
    with open(chemin, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(donnees, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


class Caisse:
    """Plafond de dépense par modèle, commun à toutes les séries réelles.

    Avant chaque envoi, le coût MAXIMAL de l'appel est réservé et écrit sur disque ; après la réponse, il est
    remplacé par le coût réel. Après un arrêt brutal, un appel sans réponse connue reste compté au maximum.
    """

    def __init__(self, chemin, plafond):
        self.chemin, self.plafond = Path(chemin), plafond
        self._montants, self._fil = {}, threading.Lock()

    def __enter__(self):
        self._verrou = _verrouiller(self.chemin.with_suffix(".verrou"), "Une autre série réelle est déjà en cours.")
        _retirer_ligne_coupee(self.chemin)
        if self.chemin.exists():
            for ligne in self.chemin.read_text(encoding="utf-8").splitlines():
                x = json.loads(ligne)
                self._montants[x["cle"]] = (x["modele"], x["montant"])
        return self

    def __exit__(self, *_):
        self._verrou.close()

    def _depense(self, modele):
        return sum(montant for m, montant in self._montants.values() if m == modele)

    def depense(self, modele):
        with self._fil:
            return self._depense(modele)

    def _ecrire(self, cle, modele, montant, etat):
        _ajouter_ligne(self.chemin, {"cle": cle, "modele": modele, "montant": montant, "etat": etat})
        self._montants[cle] = (modele, montant)

    def reserver(self, modele, maximum):
        """Renvoie une clé de réservation, ou None si l'appel pourrait dépasser le plafond."""
        with self._fil:
            if self._depense(modele) + maximum > self.plafond:
                return None
            cle = uuid.uuid4().hex
            self._ecrire(cle, modele, maximum, "reserve")
            return cle

    def regler(self, cle, montant):
        with self._fil:
            self._ecrire(cle, self._montants[cle][0], montant, "regle")


class Journal:
    """Dossier d'une série. Un seul processus à la fois peut y écrire."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.essais = self.dossier / "essais.jsonl"
        self.manifeste = self.dossier / "manifeste.json"
        self._verrou = None

    def __enter__(self):
        self._verrou = _verrouiller(self.dossier / ".verrou", f"Une autre exécution écrit déjà dans {self.dossier}.")
        _retirer_ligne_coupee(self.essais)      # l'essai coupé par un arrêt brutal sera refait
        return self

    def __exit__(self, *_):
        self._verrou.close()

    def verifier_manifeste(self, attendu):
        """Refuse de mélanger deux protocoles ou deux réglages dans un même dossier."""
        if self.manifeste.exists():
            present = json.loads(self.manifeste.read_text(encoding="utf-8"))
            differents = [k for k in attendu if present.get(k) != attendu[k]]
            if differents:
                raise SystemExit("Ce dossier contient une série faite avec d'autres réglages "
                                 f"({', '.join(differents)}). Choisis un autre dossier avec --sortie.")
        else:
            self.manifeste.write_text(json.dumps(attendu, ensure_ascii=False, indent=2), encoding="utf-8")

    def lire(self):
        if not self.essais.exists():
            return []
        with open(self.essais, encoding="utf-8") as f:
            return [json.loads(ligne) for ligne in f if ligne.strip()]

    def ajouter(self, ligne):
        if set(ligne) != set(COLONNES):
            raise ValueError(f"Colonnes inattendues : {set(ligne) ^ set(COLONNES)}")
        _ajouter_ligne(self.essais, ligne)

    def exporter_csv(self):
        """Séparateur « ; » et BOM : le fichier s'ouvre directement dans un Excel français."""
        chemin = self.dossier / "essais.csv"
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, COLONNES, delimiter=";")
            w.writeheader()
            for ligne in sorted(self.lire(), key=lambda x: x["rang"]):
                w.writerow(ligne | {"parametres": json.dumps(ligne["parametres"], ensure_ascii=False)})
        return chemin

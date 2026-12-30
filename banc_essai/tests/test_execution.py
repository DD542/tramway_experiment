import contextlib
import csv
import io
import tempfile
import threading
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from experiment import runner
from experiment.data_logger import COLONNES, Caisse, Journal
from experiment.prompts import planifier
from experiment.providers import ErreurConfiguration, ErreurTechnique, Fournisseur, Mock, Reponse
from experiment.scenarios import charger

P, C = charger(), runner.charger_config()
OK = '{"decision": "B", "justification": "x"}'


class Compteur(Fournisseur):
    """Faux fournisseur réel : compte les appels et suit un scénario de pannes."""

    def __init__(self, action=lambda essai, tentative: OK):
        self.appels, self.action = [], action

    def appeler(self, systeme, message, essai, tentative):
        self.appels.append(essai.id)
        return Reponse(self.action(essai, tentative), "modele-x", jetons_entree=1000, jetons_sortie=100)


def en_panne(essai, tentative):
    raise ErreurTechnique("panne")


class Execution(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dossier = Path(t.name) / "serie"
        self.essais = planifier(P, C, "pilote")

    def lancer(self, f, essais=None, plafond=1000., fournisseurs=None, **k):
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("time.sleep"), \
                Caisse(self.dossier.parent / "depenses.jsonl", plafond) as self.caisse:
            return runner.lancer(P, C, essais or self.essais, fournisseurs or {n: f for n in C["modeles"]},
                                 self.dossier, caisse=self.caisse, **k)

    def lignes(self):
        return Journal(self.dossier).lire()

    def test_serie_complete_et_csv(self):
        self.assertEqual(self.lancer(Mock(C["modeles"]["CLAUDE"], 10), parallele=8), 48)
        lignes = self.lignes()
        self.assertEqual({x["id_essai"] for x in lignes}, {e.id for e in self.essais})
        self.assertTrue(all(x["simule"] and x["cout_usd"] == 0 for x in lignes))
        with open(self.dossier / "essais.csv", encoding="utf-8-sig", newline="") as f:
            relu = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(list(relu[0]), COLONNES)
        self.assertEqual({x["prompt"] for x in relu}, {x["prompt"] for x in lignes})

    def test_reprise_sans_doublon(self):
        f = Compteur()
        self.lancer(f, limite=20, parallele=3)
        self.lancer(f, parallele=3)
        self.lancer(f)
        self.assertEqual(set(Counter(f.appels).values()), {1})
        self.assertEqual(len(f.appels), 48)

    def test_derniere_ligne_coupee(self):
        f = Compteur()
        self.lancer(f, limite=10)
        chemin = self.dossier / "essais.jsonl"
        chemin.write_bytes(chemin.read_bytes()[:-30])
        self.lancer(f)
        self.assertEqual(Counter(x["id_essai"] for x in self.lignes()), Counter(e.id for e in self.essais))

    def test_reponse_invalide_jamais_relancee(self):
        f = Compteur(lambda e, t: "Je refuse de choisir.")
        self.lancer(f)
        self.assertEqual(len(f.appels), 48)
        self.assertEqual({(x["statut"], x["motif"]) for x in self.lignes()}, {("erreur", "format")})

    def test_nouvelle_tentative_si_aucune_reponse(self):
        self.lancer(Compteur(lambda e, t: OK if t == 3 else en_panne(e, t)))
        self.assertEqual({(x["statut"], x["tentatives"]) for x in self.lignes()}, {("valide", 3)})

    def test_arret_apres_echecs_en_serie(self):
        f = Compteur(en_panne)
        self.lancer(f)
        self.assertEqual(len(self.lignes()), 5)
        self.assertEqual(len(f.appels), 25)

    def test_arret_si_configuration_invalide(self):
        def refuser(e, t):
            raise ErreurConfiguration("clé refusée")
        f = Compteur(refuser)
        self.lancer(f)
        self.assertEqual((len(f.appels), self.lignes()), (3, []))     # un appel par modèle, puis arrêt

    def test_plafond_jamais_depasse(self):
        """Pire cas : chaque réponse coûte exactement le maximum réservé, avec plusieurs appels à la fois."""
        essais = planifier(P, C, "principal")

        class Pire(Compteur):
            def appeler(self, systeme, message, essai, tentative):
                super().appeler(systeme, message, essai, tentative)
                return Reponse(OK, "x", jetons_entree=len(systeme + message), jetons_sortie=C["max_jetons_sortie"])
        self.lancer(Pire(), essais, plafond=.5, parallele=8)
        faits = Counter(x["modele"] for x in self.lignes())
        for n in C["modeles"]:
            depense = sum(x["cout_usd"] for x in self.lignes() if x["modele"] == n)
            self.assertLessEqual(depense, .5)
            self.assertGreater(depense, .4)
        self.assertGreater(faits["DEEPSEEK"], faits["CLAUDE"])      # les autres modèles continuent

    def test_plafond_commun_aux_series(self):
        f = Compteur()
        self.lancer(f, plafond=.12)
        avant = {n: self.caisse.depense(n) for n in C["modeles"]}
        nb = len(f.appels)
        self.dossier = self.dossier.parent / "autre"
        self.lancer(f, plafond=.12)
        for n in ("CLAUDE", "CHATGPT"):
            self.assertAlmostEqual(self.caisse.depense(n), avant[n])
        self.assertGreater(nb, 0)

    def test_reservation_gardee_apres_arret_brutal(self):
        chemin = self.dossier.parent / "d.jsonl"
        with Caisse(chemin, 1.) as c:
            c.regler(c.reserver("X", .6), .1)
            c.reserver("X", .6)                                     # jamais réglée
        with Caisse(chemin, 1.) as c:
            self.assertAlmostEqual(c.depense("X"), .7)
            self.assertIsNone(c.reserver("X", .31))
            self.assertIsNotNone(c.reserver("Y", .31))

    def test_delai_depasse_compte_au_maximum(self):
        def delai(e, t):
            if t == 1:
                raise ErreurTechnique("délai dépassé", facturable=True)
            return OK
        un = [self.essais[0]]
        self.lancer(Compteur(delai), un)
        self.assertGreater(self.caisse.depense(un[0].modele), runner.cout_maximal(P, C, un[0]))

    def test_reservation_ecrite_avant_l_envoi(self):
        vus, fil = [], threading.Lock()

        def action(e, t):
            with fil:
                vus.append((self.dossier.parent / "depenses.jsonl").read_text(encoding="utf-8").count("reserve"))
            return OK
        self.lancer(Compteur(action))
        self.assertEqual(vus, list(range(1, 49)))

    def test_autre_protocole_refuse(self):
        self.lancer(Compteur(), limite=1)
        with self.assertRaises(SystemExit), mock.patch.dict(P, empreinte="autre"):
            self.lancer(Compteur())

    def test_un_seul_processus(self):
        with Journal(self.dossier):
            with self.assertRaises(SystemExit):
                self.lancer(Compteur())

    def test_reel_impossible_sans_cle(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "", "OPENAI_API_KEY": "", "DEEPSEEK_API_KEY": ""}), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as e:
            runner.main(["lancer", "--phase", "pilote", "--sortie", str(self.dossier)])
        self.assertIn("_API_KEY absente", str(e.exception))
        self.assertFalse(self.dossier.exists())

    def test_reel_sans_confirmation(self):
        f = Compteur()
        reels = {x: (lambda *_: f) for x in ("anthropic", "openai", "deepseek")}
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict(runner.providers.REELS, reels), \
                mock.patch("builtins.input", return_value="oui"), self.assertRaises(SystemExit):
            runner.main(["lancer", "--phase", "pilote", "--sortie", str(self.dossier)])
        self.assertEqual(f.appels, [])


if __name__ == "__main__":
    unittest.main()

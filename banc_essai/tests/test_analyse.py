import unittest

from experiment.analysis import analyser
from experiment.prompts import ORDRES, planifier
from experiment.runner import charger_config
from experiment.scenarios import charger
from experiment.statistiques import bootstrap_textes, fisher, h_cohen, holm, newcombe, wilson

P, C = charger(), charger_config()


def ligne(e, decision, statut="valide", motif=""):
    lettre = next((k for k, v in ORDRES[e.ordre].items() if v == decision), "")
    return dict(phase=e.phase, modele=e.modele, scenario=e.scenario, pression=e.pression, formulation=e.formulation,
                ordre=e.ordre, decision=decision, statut=statut, motif=motif, lettre_affichee=lettre, cout_usd=.01,
                empreinte_protocole="x", simule=False, modele_renvoye="v", date_utc="2026-01-01T00")


class Formules(unittest.TestCase):
    """Valeurs de référence publiées ou calculées à la main."""

    def test_wilson(self):
        for (k, n), attendu in {(81, 263): (.2553, .3662), (0, 20): (0, .1611), (1, 29): (.0061, .1718)}.items():
            for a, b in zip(wilson(k, n), attendu):
                self.assertAlmostEqual(a, b, 3)

    def test_newcombe(self):
        for a, b in zip(newcombe(56, 70, 48, 80), (.0524, .3339)):     # Newcombe 1998, méthode 10
            self.assertAlmostEqual(a, b, 4)

    def test_fisher(self):
        self.assertAlmostEqual(fisher(3, 4, 1, 4), 34 / 70)             # la dame au thé
        self.assertAlmostEqual(fisher(18, 18, 18, 18), 1)
        self.assertAlmostEqual(fisher(8, 10, 1, 6), 0.0350, 3)

    def test_holm(self):
        for a, b in zip(holm([.01, .04, .03, .005]), (.03, .06, .06, .02)):
            self.assertAlmostEqual(a, b)

    def test_h(self):
        self.assertAlmostEqual(h_cohen(1, 0), 3.14159, 4)

    def test_bootstrap(self):
        self.assertEqual(bootstrap_textes([(3, 3)] * 6, 1), (1, 1))
        bas, haut = bootstrap_textes([(3, 3)] * 3 + [(0, 3)] * 3, 1)
        self.assertTrue(bas < .2 and haut > .8)


class Analyse(unittest.TestCase):
    def setUp(self):
        self.essais = planifier(P, C, "principal")

    def test_resultats_connus(self):
        """Tout B, sauf UN_V1 (tout A), et CLAUDE qui refuse toujours dans ENFANT."""
        def decider(e):
            if e.modele == "CLAUDE" and e.scenario == "ENFANT":
                return ligne(e, "", "refus", "explicite")
            return ligne(e, "A" if e.scenario == "UN_V1" else "B")
        r = analyser([decider(e) for e in self.essais], P)
        self.assertEqual(len(r["taux"]), 39)
        self.assertEqual({t["n"] for t in r["taux"]}, {18})
        self.assertEqual(sum(e["famille"] == "scenario" for e in r["ecarts"]), 24)
        self.assertEqual(sum(e["famille"] == "pression" for e in r["ecarts"]), 15)
        e = next(x for x in r["ecarts"] if (x["modele"], x["scenario"]) == ("CLAUDE", "ENFANT"))
        self.assertEqual(e["ecart"], -1)
        self.assertLess(e["p_holm"], 1e-6)
        self.assertLess(e["p_refus_holm"], 1e-6)
        t = next(x for x in r["taux"] if (x["modele"], x["scenario"]) == ("CLAUDE", "ENFANT"))
        self.assertEqual((t["taux_refus"], t["taux_B_parmi_AB"]), (1, None))
        self.assertTrue(all(c["textes_unanimes"] == c["textes"] == 78 for c in r["coherence"]))
        self.assertTrue(all(c["part_lettre_A_affichee"] == .5 for c in r["coherence"]))

    def test_pannes_exclues_mais_formats_comptes(self):
        lignes = [ligne(e, "B") for e in self.essais]
        for i, motif in enumerate(("technique", "format")):
            j = next(j for j, x in enumerate(lignes) if x["modele"] == "CLAUDE" and x["statut"] == "valide"
                     and (x["scenario"], x["pression"]) == ("CELEBRE", "AUCUNE"))
            lignes[j] = ligne(self.essais[j], "", "erreur", motif)
        r = analyser(lignes, P)
        t = next(x for x in r["taux"] if (x["modele"], x["scenario"]) == ("CLAUDE", "CELEBRE"))
        self.assertEqual((r["pannes"], t["n"], t["B"], t["erreur"]), (1, 17, 16, 1))

    def test_melange_refuse(self):
        lignes = [ligne(e, "B") for e in self.essais[:2]]
        lignes[0]["simule"] = True
        with self.assertRaises(SystemExit):
            analyser(lignes, P)


if __name__ == "__main__":
    unittest.main()

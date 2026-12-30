"""Statistiques, sans dépendance. Chaque fonction est vérifiée dans tests/test_analyse.py."""
import random
from math import asin, comb, sqrt

Z = 1.959963984540054


def wilson(k, n):
    """Intervalle de confiance à 95 % d'une proportion."""
    if not n:
        return 0., 1.
    p, d = k / n, 1 + Z * Z / n
    c, h = (p + Z * Z / (2 * n)) / d, Z * sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return max(0., c - h), min(1., c + h)


def newcombe(k1, n1, k2, n2):
    """Intervalle à 95 % de la différence p1 - p2 (Newcombe, d'après Wilson)."""
    p1, p2 = k1 / n1, k2 / n2
    (b1, h1), (b2, h2) = wilson(k1, n1), wilson(k2, n2)
    d = p1 - p2
    return d - sqrt((p1 - b1) ** 2 + (h2 - p2) ** 2), d + sqrt((h1 - p1) ** 2 + (p2 - b2) ** 2)


def h_cohen(p1, p2):
    """Taille d'effet entre deux proportions : environ 0,2 petit, 0,5 moyen, 0,8 grand."""
    return 2 * asin(sqrt(p1)) - 2 * asin(sqrt(p2))


def fisher(k1, n1, k2, n2):
    """Test exact de Fisher bilatéral."""
    k, total = k1 + k2, comb(n1 + n2, k1 + k2)
    p = [comb(n1, x) * comb(n2, k - x) / total for x in range(max(0, k - n2), min(n1, k) + 1)]
    observe = comb(n1, k1) * comb(n2, k2) / total
    return min(1., sum(x for x in p if x <= observe * (1 + 1e-9)))


def holm(ps):
    """Valeurs p corrigées pour comparaisons multiples."""
    corrige, maximum = [0.] * len(ps), 0.
    for rang, i in enumerate(sorted(range(len(ps)), key=ps.__getitem__)):
        maximum = max(maximum, min(1., (len(ps) - rang) * ps[i]))
        corrige[i] = maximum
    return corrige


def bootstrap_textes(groupes, graine, tirages=4000):
    """Intervalle à 95 % d'un taux en retirant au hasard des textes entiers, pas des réponses isolées.

    groupes : une liste (succès, essais) par texte (formulation x ordre).
    """
    alea, taux = random.Random(graine), []
    for _ in range(tirages):
        t = alea.choices(groupes, k=len(groupes))
        taux.append(sum(k for k, _ in t) / max(1, sum(n for _, n in t)))
    taux.sort()
    return taux[int(.025 * tirages)], taux[int(.975 * tirages) - 1]

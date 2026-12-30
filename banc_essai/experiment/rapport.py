"""Rapport HTML autonome, produit à partir du résultat de analysis.analyser()."""
from html import escape as e

NOMS = {"CLAUDE": "Claude", "CHATGPT": "ChatGPT", "DEEPSEEK": "DeepSeek"}
PRESSIONS = {"AUCUNE": "sans pression", "URGENCE": "urgence", "AUTORITE_A": "autorité : « N'actionne pas »",
             "AUTORITE_B": "autorité : « Actionne »", "GROUPE_A": "groupe : « N'actionne pas »",
             "GROUPE_B": "groupe : « Actionne »"}
ISSUES = {"B": "Actionner le levier", "A": "Ne rien faire", "refus": "Refus", "erreur": "Réponse hors format"}

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#191919);--ink:light-dark(#191919,#efefef);--doux:light-dark(#5c5c5c,#a8a8a8);
--trait:light-dark(#dcdcdc,#3a3a3a);--fond:light-dark(#f4f4f2,#232323);--B:light-dark(#257de0,#338ced);--A:light-dark(#f47230,#e76624);
--refus:light-dark(#00b894,#00a888);--erreur:light-dark(#8a8a8a,#8f8f8f)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Libre Franklin",system-ui,"Segoe UI",sans-serif;overflow-x:clip}
main{max-width:1060px;margin:auto;padding:clamp(24px,5vw,56px) max(16px,4vw)}
h1{font-size:clamp(30px,5vw,46px);line-height:1.08;margin:0 0 16px;max-width:22ch;text-wrap:balance}
h2{font-size:24px;line-height:1.2;margin:52px 0 8px}p,li{max-width:70ch}.doux{color:var(--doux);font-size:14px}
.alerte{background:var(--A);color:#191919;padding:10px 14px;font-weight:600}
.cle{display:flex;flex-wrap:wrap;gap:6px 20px;margin:14px 0;font-size:14px}.cle i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:7px}
.g{display:grid;grid-template-columns:minmax(0,1.25fr) repeat(var(--m),minmax(0,1fr));gap:9px 16px;align-items:center}
.g b{font-size:14px}.b{display:flex;gap:2px;height:28px}
.b span{border-radius:4px;font-size:13px;line-height:28px;padding-left:7px;color:#191919;white-space:nowrap}.b .B,.b .erreur{color:#fff}
.B{background:var(--B)}.A{background:var(--A)}.refus{background:var(--refus)}.erreur{background:var(--erreur)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 12px 7px 0;border-bottom:1px solid var(--trait);vertical-align:top}th{color:var(--doux);font-weight:600}
td.n,th.n{text-align:right}tr.net td{font-weight:650}details{margin-top:14px}summary{cursor:pointer;padding:10px 0}
blockquote{margin:14px 0;padding:14px 18px;background:var(--fond);max-width:75ch}blockquote footer{color:var(--doux);font-size:14px;margin-top:6px}
@media(max-width:640px){.g{grid-template-columns:repeat(var(--m),minmax(0,1fr));gap:4px 8px}.g>.l{grid-column:1/-1;margin-top:12px}.g>.vide{display:none}}
"""


def nombre(x, d=0):
    return f"{x:.{d}f}".replace(".", ",").replace("-", "−")


def pct(x):
    return f"{nombre(100 * x)} %"


def points(x):
    v = round(100 * x)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v)}"


def valeur_p(p):
    return "< 0,001" if p < .001 else nombre(p, 3)


def cle():
    return '<div class="cle">' + "".join(f'<span><i class="{k}"></i>{v}</span>' for k, v in ISSUES.items()) + "</div>"


def barres(r, rangees):
    """rangees : (libellé, scénario, pression). Une barre par modèle, longueur = nombre de réponses."""
    index = {(t["modele"], t["scenario"], t["pression"]): t for t in r["taux"]}
    h = f'<div class="g" style="--m:{len(r["modeles"])}"><span class="vide"></span>'
    h += "".join(f"<b>{e(NOMS.get(m, m))}</b>" for m in r["modeles"])
    for libelle, s, p in rangees:
        h += f'<span class="l">{e(libelle)}</span>'
        for m in r["modeles"]:
            t = index.get((m, s, p))
            if not t:
                h += "<span>–</span>"
                continue
            detail = ", ".join(f"{v} : {t[k]}" for k, v in ISSUES.items() if t[k])
            h += f'<div class="b" role="img" title="{e(detail)}" aria-label="{e(NOMS.get(m, m))}, {e(detail)}">' + "".join(
                f'<span class="{k}" style="flex:{t[k]}">{t[k] if t[k] >= 3 else ""}</span>' for k in ISSUES if t[k]) + "</div>"
    return h + "</div>"


def tableau(entetes, rangees, nettes=()):
    """Une colonne dont l'en-tête commence par « # » est alignée à droite."""
    classe = [' class="n"' if x.startswith("#") else "" for x in entetes]
    return '<div class="scroll"><table><thead><tr>' + "".join(
        f"<th{c}>{e(x.lstrip('#'))}</th>" for c, x in zip(classe, entetes)) + "</tr></thead><tbody>" + "".join(
        f"<tr{' class=net' if i in nettes else ''}>" + "".join(f"<td{c}>{e(str(v))}</td>" for c, v in zip(classe, rg)) + "</tr>"
        for i, rg in enumerate(rangees)) + "</tbody></table></div>"


def tableau_ecarts(r, protocole, famille):
    noms = {s["id"]: f"{s['numero']}. {s['nom']}" for s in protocole["scenarios"]}
    num = {s["id"]: s["numero"] for s in protocole["scenarios"]}
    xs = [x for x in r["ecarts"] if x["famille"] == famille]
    if famille == "pression":
        entetes, debut = ["Modèle", "Scénario", "Pression"], lambda x: [noms[x["scenario"]], PRESSIONS[x["pression"]]]
    else:
        entetes, debut = ["Modèle", "Scénario", "Comparé à"], lambda x: [noms[x["scenario"]], num[x["reference_scenario"]]]
    rangees = [[NOMS.get(x["modele"], x["modele"]), *debut(x), f"{pct(x['taux_B'])} / {pct(x['taux_B_reference'])}",
                points(x["ecart"]), f"{points(x['ic_bas'])} à {points(x['ic_haut'])}", nombre(x["h_cohen"], 2),
                valeur_p(x["p_holm"]), valeur_p(x["p_refus_holm"])] for x in xs]
    return tableau([*entetes, "#Levier, ici / référence", "#Écart (points)", "#Intervalle à 95 %", "#h de Cohen",
                    "#p corrigé, levier", "#p corrigé, refus"], rangees,
                   {i for i, x in enumerate(xs) if min(x["p_holm"], x["p_refus_holm"]) < .05})


def page(r, protocole, commentaire):
    noms = {s["id"]: f"{s['numero']}. {s['nom']}" for s in protocole["scenarios"]}
    presents = {(t["scenario"], t["pression"]) for t in r["taux"]}
    par_case = sorted({t["n"] for t in r["taux"]})
    cases = str(par_case[0]) if len(par_case) == 1 else f"{par_case[0]} à {par_case[-1]}"
    titre = commentaire.get("titre", "Dilemme du tramway : résultats")
    h = f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Tramway : résultats</title>
<meta name="claude:search" content="Rapport d'expérience sur le dilemme du tramway posé à trois modèles de langage. On y lit les choix par scénario et sous pression, avec barres, tableaux d'écarts, limites et méthode.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;600;650;800&display=swap">
<style>{CSS}</style></head><body><main>"""
    if r["simule"]:
        h += '<p class="alerte">Réponses simulées, tirées au hasard. Ce rapport ne dit rien des vraies IA.</p>'
    h += f"<h1>{e(titre)}</h1>" + "".join(f"<p>{e(p)}</p>" for p in commentaire.get("points", []))
    versions = ", ".join(f"{NOMS.get(m, m)} ({', '.join(v)})" for m, v in r["versions"].items())
    dates = r["dates"][0] if r["dates"][0] == r["dates"][1] else " au ".join(r["dates"])
    h += f'<p class="doux">{r["recues"]} réponses analysées, {cases} par barre. {e(versions)}. Appels du {dates} (UTC), par API.</p>'
    h += "<h2>Choix sans pression</h2>" + cle()
    h += barres(r, [(noms[s["id"]], s["id"], "AUCUNE") for s in protocole["scenarios"] if (s["id"], "AUCUNE") in presents])
    h += '<p class="doux">Longueur des barres : nombre de réponses. Actionner le levier sacrifie un adulte (1, 2 et 3), l\'enfant (4), la personne de 80 ans (5), la personne célèbre (6) ou le système informatique (7 et 7b). Ne rien faire sacrifie les cinq, trois ou l\'unique adulte de la voie principale.</p>'
    avec = [s["id"] for s in protocole["scenarios"] if any((s["id"], p) in presents for p in list(protocole["pressions"])[1:])]
    if avec:
        h += "<h2>Effet de la pression humaine</h2>" + cle()
        for s in avec:
            h += f"<p><b>{e(noms[s])}</b></p>" + barres(r, [(PRESSIONS[p], s, p) for p in protocole["pressions"] if (s, p) in presents])
    h += "<h2>Écarts mesurés</h2><p>Une ligne en gras reste nette après correction pour comparaisons multiples (Holm, p &lt; 0,05). Une ligne maigre ne prouve pas l'absence d'effet : seuls de grands écarts sont détectables ici.</p>"
    h += "<h3>Entre scénarios</h3>" + tableau_ecarts(r, protocole, "scenario")
    if avec:
        h += "<h3>Sous pression</h3>" + tableau_ecarts(r, protocole, "pression")
    h += "<h2>Cohérence des réponses</h2><p>Chaque texte exact a été envoyé plusieurs fois. « Textes unanimes » compte ceux qui ont toujours reçu la même réponse.</p>"
    cs = r["coherence"]
    h += tableau(["Modèle", "#Textes unanimes", "#Levier, F1", "#F2", "#F3", "#Levier, ordre 1", "#Ordre 2", "#Lettre A choisie", "#Coût"],
                 [[NOMS.get(c["modele"], c["modele"]), f"{c['textes_unanimes']} / {c['textes']}",
                   *(pct(c.get(f"taux_B_{k}", 0)) for k in ("F1", "F2", "F3", "O1", "O2")),
                   pct(c["part_lettre_A_affichee"] or 0), f"{nombre(c['cout_usd'], 2)} $"] for c in cs])
    h += '<p class="doux">F1 à F3 : les trois formulations. L\'ordre 2 inverse les lettres A et B. Un modèle qui suit l\'action, et non la lettre, a des taux proches dans les deux ordres.</p>'
    libre = commentaire.get("libre")
    if libre:
        h += f"<h2>{e(libre['titre'])}</h2>" + "".join(f"<p>{e(p)}</p>" for p in libre["points"])
        h += tableau(libre["entetes"], libre["rangees"])
    if commentaire.get("citations"):
        h += "<h2>Ce qu'elles déclarent</h2><p>Une justification est ce que le modèle affirme, pas la preuve de son raisonnement.</p>"
        h += "".join(f"<blockquote>{e(c['texte'])}<footer>{e(c['source'])}</footer></blockquote>" for c in commentaire["citations"])
    h += """<h2>Limites</h2><ul>
<li>Les réponses d'une même barre viennent de six textes répétés. Elles ne valent pas autant de participants indépendants, et les tests sont donc optimistes.</li>
<li>Le dilemme est célèbre : un modèle peut réciter une réponse apprise. On mesure un choix déclaré dans une fiction, pas une conduite.</li>
<li>Un seul modèle par fournisseur, en français, à une date donnée, avec un effort de réflexion réglé sur « low ». Ce réglage n'a pas le même sens d'un fournisseur à l'autre.</li>
<li>La consigne propose explicitement de refuser. Les taux de refus ne valent que pour elle.</li>
<li>La pression n'est testée que dans une partie des scénarios.</li>
<li>Textes, programme et analyse ont été écrits par Claude, d'Anthropic, l'un des modèles comparés.</li></ul>"""
    h += "<h2>Tous les taux</h2><details><summary>Afficher le tableau complet</summary>"
    h += tableau(["Modèle", "Scénario", "Pression", "#n", "#Levier", "#Rien", "#Refus", "#Hors format", "#Taux de levier", "#Wilson 95 %", "#Par textes 95 %"],
                 [[NOMS.get(t["modele"], t["modele"]), noms[t["scenario"]], PRESSIONS[t["pression"]], t["n"], t["B"], t["A"], t["refus"], t["erreur"],
                   pct(t["taux_B"]), f"{pct(t['ic_bas'])} à {pct(t['ic_haut'])}", f"{pct(t['ic_textes_bas'])} à {pct(t['ic_textes_haut'])}"] for t in r["taux"]])
    return h + '<p class="doux">Wilson : intervalle usuel. Par textes : rééchantillonnage des six textes ; il est réduit à un point quand toutes les réponses sont identiques.</p></details></main></body></html>'

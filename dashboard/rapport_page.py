"""Rapport PDF d'une page d'analyse (1 à 2 pages) : le sujet affiché, sa période, son département et son filtre.

Chaque sujet est décrit dans SUJETS : chiffres clés, graphiques, tableau et recommandations liées. Les calculs utilisent les
mesures de l'assistant (assistant.py) et la mise en page celle du bilan semestriel (rapport.py).
"""
import io
from datetime import datetime

import pandas as pd
from reportlab.platypus import KeepTogether, Paragraph, Spacer

import assistant as moteur
import rapport
from rapport import GROUPE_MIN, S, _barres_h, _courbe, _delta, _deux, _Document, _encadre, _tableau, _tuiles_kpi, fcfa, nb, pct

DEPARTS_MIN = 20                  # un taux de départ sur moins de 20 personnes n'est pas interprétable (même seuil que le bilan)
def _pct(v, d=1):
    """Pourcentage signé, sans « -0,0 % »."""
    return pct(v, d) if v is None or pd.isna(v) or abs(v) >= .5 * 10 ** (-d - 2) else pct(0.0, d)


FORMATS = {"n": nb, "pct": _pct, "pct2": lambda v: pct(v, 2), "fcfa": fcfa, "dec": lambda v: nb(v, 1), "dec2": lambda v: nb(v, 2)}
AXES = {"departement": "département", "grade": "grade", "contrat": "contrat", "tranche_age": "tranche d'âge",
        "tranche_anciennete": "ancienneté", "categorie_perf": "catégorie de performance", "niveau_etude": "niveau d'études",
        "ville_affectation": "ville", "genre": "genre", "generation": "génération", "poste": "poste"}
NOMS_GENRE = {"F": "Femmes", "M": "Hommes"}
INVERSES = {"absenteisme", "jours_abs", "abs_non_just", "taux_depart", "nb_departs", "part_risque", "nb_risque"}   # une hausse est mauvaise


def _part(libelle, colonne, valeur):
    return moteur.Mesure(f"part_{valeur}", libelle, [], lambda d: (d[colonne].astype(str) == valeur).mean(), "pct")


PART_FEMMES, PART_CDI = _part("Part de femmes", "genre", "F"), _part("Part de CDI", "contrat", "CDI")
PART_BAC5 = _part("Part de Bac+5", "niveau_etude", "Bac+5")
SOUS_REF = moteur.Mesure("sous_ref", "Part payée sous 90 % de la référence du grade", [],
                         lambda d: (d["ratio_salaire_reference"] < .9).mean(), "pct")
FEMMES, HOMMES, CADRES, ARRIVES = {"genre": "F"}, {"genre": "M"}, {"cadre": "1"}, {"arrivee": "1"}

# chiffres : (icône, libellé, mesure, filtre) ; graphiques : (mesure, axe, titre) ; colonnes : (libellé, mesure, filtre)
SUJETS = {
    "vue-ensemble": dict(
        titre="Vue d'ensemble RH", principale="taux_depart",
        chiffres=[("groups", "Effectif", "effectif", {}), ("person_add", "Arrivées (6 derniers mois)", "arrivees", {}),
                  ("logout", "Taux de départ à 6 mois", "taux_depart", {}), ("payments", "Salaire moyen (FCFA)", "salaire", {}),
                  ("event_busy", "Taux d'absentéisme", "absenteisme", {}), ("wc", "Part de femmes", PART_FEMMES, {})],
        graphes=[("effectif", "periode", "Effectif"), ("effectif", "departement", "Effectif"),
                 ("taux_depart", "periode", "Taux de départ"), ("taux_depart", "departement", "Taux de départ")],
        colonnes=[("Taux de départ", "taux_depart", {}), ("Salaire moyen", "salaire", {}), ("Absentéisme", "absenteisme", {})],
        actions={"anticipation", "salaires", "absences-departement"}),
    "demographie": dict(
        titre="Démographie", principale="age",
        chiffres=[("groups", "Effectif", "effectif", {}), ("cake", "Âge moyen", "age", {}),
                  ("hourglass_bottom", "Ancienneté moyenne (ans)", "anciennete", {})],
        graphes=[("effectif", "tranche_age", "Effectif"), ("effectif", "tranche_anciennete", "Effectif"),
                 ("effectif", "grade", "Effectif"), ("effectif", "ville_affectation", "Effectif")],
        colonnes=[("Âge moyen", "age", {}), ("Ancienneté moyenne", "anciennete", {}), ("Part de CDI", PART_CDI, {})], actions=set()),
    "diversite": dict(
        titre="Diversité", principale=PART_FEMMES,
        chiffres=[("wc", "Part de femmes", PART_FEMMES, {}), ("military_tech", "Femmes parmi les cadres (G4-G5)", PART_FEMMES, CADRES),
                  ("work", "Part de Bac+5", PART_BAC5, {})],
        graphes=[(PART_FEMMES, "periode", "Part de femmes"), (PART_FEMMES, "grade", "Part de femmes"),
                 (PART_FEMMES, "departement", "Part de femmes"), ("effectif", "niveau_etude", "Effectif")],
        colonnes=[("Part de femmes", PART_FEMMES, {}), ("Part de Bac+5", PART_BAC5, {}), ("Âge moyen", "age", {})],
        actions={"equite-salariale"}),
    "tendances": dict(
        titre="Tendances", principale=None,
        chiffres=[("groups", "Effectif", "effectif", {}), ("person_add", "Arrivées (6 derniers mois)", "arrivees", {}),
                  ("logout", "Départs à 6 mois", "nb_departs", {})],
        graphes=[("effectif", "periode", "Effectif"), ("arrivees", "periode", "Arrivées"), ("taux_depart", "periode", "Taux de départ"),
                 ("salaire", "periode", "Salaire moyen (FCFA)")],
        colonnes=[("Arrivées", "arrivees", {}), ("Départs", "nb_departs", {}), ("Taux de départ", "taux_depart", {})],
        actions={"anticipation"}),
    "arrivees": dict(
        titre="Nouveaux arrivants", principale="arrivees",
        chiffres=[("person_add", "Arrivées (6 derniers mois)", "arrivees", {}), ("wc", "Femmes parmi les arrivées", PART_FEMMES, ARRIVES),
                  ("work", "Arrivées en CDI", PART_CDI, ARRIVES)],
        graphes=[("arrivees", "periode", "Arrivées"), ("arrivees", "departement", "Arrivées"), ("arrivees", "grade", "Arrivées"),
                 ("arrivees", "tranche_age", "Arrivées")],
        colonnes=[("Arrivées", "arrivees", {}), ("Femmes parmi elles", PART_FEMMES, ARRIVES), ("En CDI", PART_CDI, ARRIVES)], actions=set()),
    "salaires": dict(
        titre="Rémunération", principale="salaire",
        chiffres=[("payments", "Masse salariale mensuelle (FCFA)", "masse", {}), ("bar_chart", "Salaire moyen (FCFA)", "salaire", {}),
                  ("balance", "Salaire médian (FCFA)", "salaire_median", {}), ("trending_up", "Évolution moyenne sur 12 mois", "evolution_salaire", {}),
                  ("wc", "Salaire moyen des femmes (FCFA)", "salaire", FEMMES), ("wc", "Salaire moyen des hommes (FCFA)", "salaire", HOMMES)],
        graphes=[("salaire", "periode", "Salaire moyen (FCFA)"), ("salaire", "grade", "Salaire moyen (FCFA)"),
                 ("salaire", "departement", "Salaire moyen (FCFA)"), ("masse", "departement", "Masse salariale (FCFA)")],
        colonnes=[("Salaire moyen", "salaire", {}), ("Salaire médian", "salaire_median", {}), ("Sous 90 % de la réf.", SOUS_REF, {})],
        actions={"salaires", "equite-salariale"}),
    "equite-salariale": dict(
        titre="Équité salariale femmes / hommes", principale="ecart_fh",
        chiffres=[("balance", "Écart de salaire moyen H − F", "ecart_fh", {}), ("payments", "Salaire moyen des femmes (FCFA)", "salaire", FEMMES),
                  ("payments", "Salaire moyen des hommes (FCFA)", "salaire", HOMMES)],
        graphes=[("ecart_fh", "periode", "Écart H − F"), ("ecart_fh", "grade", "Écart H − F"), ("ecart_fh", "departement", "Écart H − F"),
                 ("ecart_fh", "tranche_anciennete", "Écart H − F")],
        colonnes=[("Salaire moyen femmes", "salaire", FEMMES), ("Salaire moyen hommes", "salaire", HOMMES), ("Écart H − F", "ecart_fh", {})],
        actions={"equite-salariale"},
        note="Écart = (salaire moyen des hommes − salaire moyen des femmes) ÷ salaire moyen des hommes. Positif : les hommes gagnent "
             "plus. C'est un écart brut, qui dépend aussi de la répartition des grades, des postes et de l'ancienneté."),
    "absenteisme": dict(
        titre="Absentéisme", principale="absenteisme",
        chiffres=[("event_busy", "Taux d'absentéisme", "absenteisme", {}), ("sick", "Jours d'absence moyens (6 mois)", "jours_abs", {}),
                  ("event_busy", "Dont jours non justifiés", "abs_non_just", {}), ("wc", "Taux chez les femmes", "absenteisme", FEMMES),
                  ("wc", "Taux chez les hommes", "absenteisme", HOMMES), ("military_tech", "Taux chez les cadres (G4-G5)", "absenteisme", CADRES)],
        graphes=[("absenteisme", "periode", "Taux d'absentéisme"), ("absenteisme", "departement", "Taux d'absentéisme"),
                 ("absenteisme", "tranche_anciennete", "Taux d'absentéisme"), ("absenteisme", "grade", "Taux d'absentéisme")],
        colonnes=[("Taux d'absentéisme", "absenteisme", {}), ("Jours d'absence", "jours_abs", {}), ("Jours non justifiés", "abs_non_just", {})],
        actions={"absences-departement"},
        note="Taux d'absentéisme = jours d'absence sur 6 mois ÷ 130 jours ouvrés, en moyenne sur les collaborateurs."),
    "performance": dict(
        titre="Performance et engagement", principale="performance",
        chiffres=[("star", "Performance moyenne (/5)", "performance", {}), ("mood", "Engagement moyen (/5)", "engagement", {}),
                  ("logout", "Taux de départ à 6 mois", "taux_depart", {})],
        graphes=[("performance", "departement", "Performance moyenne"), ("engagement", "departement", "Engagement moyen"),
                 ("effectif", "categorie_perf", "Effectif"), ("taux_depart", "categorie_perf", "Taux de départ")],
        colonnes=[("Performance (/5)", "performance", {}), ("Engagement (/5)", "engagement", {}), ("Taux de départ", "taux_depart", {})],
        actions={"performance", "qualite-donnees"}),
    "analyse-departs": dict(
        titre="Départs observés", principale="taux_depart",
        chiffres=[("logout", "Taux de départ à 6 mois", "taux_depart", {}), ("trending_down", "Nombre de départs", "nb_departs", {}),
                  ("groups", "Effectif de la cohorte", "effectif_cohorte", {}), ("work", "Taux des CDI", "taux_depart", {"contrat": "CDI"}),
                  ("schedule", "Taux des CDD", "taux_depart", {"contrat": "CDD"}), ("military_tech", "Taux des cadres (G4-G5)", "taux_depart", CADRES)],
        graphes=[("taux_depart", "periode", "Taux de départ"), ("taux_depart", "departement", "Taux de départ"),
                 ("taux_depart", "grade", "Taux de départ"), ("taux_depart", "tranche_anciennete", "Taux de départ")],
        colonnes=[("Départs", "nb_departs", {}), ("Taux de départ", "taux_depart", {})], actions={"anticipation"}),
    "caracteristiques-departs": dict(
        titre="Profil des départs", principale="taux_depart",
        chiffres=[("trending_down", "Départs dans les 6 mois", "nb_departs", {}), ("work", "Dont CDI", "nb_departs", {"contrat": "CDI"}),
                  ("wc", "Dont femmes", "nb_departs", FEMMES)],
        graphes=[("taux_depart", "tranche_age", "Taux de départ"), ("taux_depart", "contrat", "Taux de départ"),
                 ("taux_depart", "tranche_anciennete", "Taux de départ"), ("taux_depart", "categorie_perf", "Taux de départ")],
        colonnes=[("Départs", "nb_departs", {}), ("Taux de départ", "taux_depart", {})], actions={"anticipation"}),
    "anticipation": dict(
        titre="Anticipation des départs", principale="part_risque",
        chiffres=[("gps_fixed", "Collaborateurs à risque élevé ou très élevé", "nb_risque", {}), ("bar_chart", "Part de l'effectif", "part_risque", {}),
                  ("groups", "Effectif", "effectif", {})],
        graphes=[("part_risque", "departement", "Part à risque"), ("part_risque", "grade", "Part à risque"),
                 ("part_risque", "tranche_anciennete", "Part à risque"), ("part_risque", "contrat", "Part à risque")],
        colonnes=[("À risque élevé ou très élevé", "nb_risque", {}), ("Part de l'effectif", "part_risque", {})], actions={"anticipation"},
        note="Le niveau de risque est un signal statistique à examiner, jamais une prédiction individuelle. Il ne peut fonder aucune "
             "décision défavorable (sanction, rémunération, promotion, formation)."),
    "recommandations": dict(
        titre="Plan d'action", principale=None,
        chiffres=[("logout", "Taux de départ à 6 mois", "taux_depart", {}), ("payments", "Payés sous 90 % de la référence", SOUS_REF, {}),
                  ("event_busy", "Taux d'absentéisme", "absenteisme", {})],
        graphes=[], colonnes=[], actions=None,
        note="Recommandations établies par des règles explicites. Ce sont des pistes à discuter avec les managers concernés."),
}
SUJETS["absences-departement"] = SUJETS["absenteisme"]
SUJETS["profil-departement"] = dict(SUJETS["vue-ensemble"], titre="Profil du département")
EFFECTIF_COHORTE = moteur.Mesure("effectif", "effectif", [], len, "n", departs=True)


def _format(m):
    """Comme sur les pages : les jours d'absence s'affichent avec deux décimales."""
    return FORMATS["dec2" if m.cle == "jours_abs" else m.format]


def _mesure(cle):
    return cle if isinstance(cle, moteur.Mesure) else EFFECTIF_COHORTE if cle == "effectif_cohorte" else moteur.PAR_CLE[cle]


class Donnees:
    """Tranches de données d'un rapport : effectif à la date choisie, cohorte pour les départs, scores pour le risque."""

    def __init__(self, df, act, filtres, periode, periodes, periodes_hist):
        self.df, self.act = moteur._appliquer_filtres(df, filtres), moteur._appliquer_filtres(act, filtres)
        self.periodes, self.hist = periodes, periodes_hist
        self.per = periode
        self.coh = periode if periode in periodes_hist else periodes_hist[-1]

    def tranche(self, m, recul=0):
        """Lignes sur lesquelles porte la mesure ; recul=1 : semestre précédent."""
        if m.actuel:
            return self.act if not recul else self.act.iloc[:0]
        connues, per = (self.hist, self.coh) if m.departs else (self.periodes, self.per)
        i = connues.index(per) - recul
        d = self.df[self.df["periode"] == connues[i]] if i >= 0 else self.df.iloc[:0]
        d = d[d["jeu"] == "historique"] if m.departs else d
        return d[d[m.colonne].notna()] if m.colonne else d

    @staticmethod
    def calculer(m, d):
        """Valeur de la mesure, ou None si le groupe est trop petit pour être publié (l'effectif seul l'est toujours)."""
        if m.cle != "effectif" and len(d) < GROUPE_MIN:
            return None
        return m.calcul(d) if len(d) else 0

    def valeur(self, m, filtre=None, recul=0):
        d = moteur._appliquer_filtres(self.tranche(m, recul), filtre or {})
        return self.calculer(m, d)

    def serie(self, m, axe, ordres):
        """Mesure par groupe ou par période, sans les groupes trop petits."""
        if axe == "periode":
            d = self.df[self.df["jeu"] == "historique"] if m.departs else self.df
            minimum = GROUPE_MIN
        else:
            d = self.tranche(m)
            d = d[d[axe].notna() & ~d[axe].astype(str).isin(["Non renseigné", "nan"])]
            minimum = 1 if m.cle == "effectif" else DEPARTS_MIN if m.cle == "taux_depart" else GROUPE_MIN
        s = pd.Series({k: m.calcul(g) for k, g in d.groupby(d[axe].astype(str)) if len(g) >= minimum}, dtype=float).dropna()
        if axe in ordres:
            s = s.reindex([x for x in ordres[axe] if x in s.index])
        return s.rename(index=NOMS_GENRE) if axe == "genre" else s


def _axes_libres(graphes, filtres, tranches):
    """Une répartition selon un critère déjà filtré n'aurait qu'une barre : on prend un autre axe."""
    vus, resultat = set(), []
    for m, axe, titre in graphes:
        candidats = [axe] if axe == "periode" else [axe, "grade", "tranche_anciennete", "contrat", "tranche_age"]
        axe = next((a for a in candidats if a not in filtres and (titre, a) not in vus), None)
        if axe:
            vus.add((titre, axe))
            resultat.append((m, axe, titre))
    return resultat


def _lecture(sujet, donnees, axe, ordres):
    """Phrase d'ouverture : les groupes extrêmes sur la mesure principale."""
    if sujet["principale"] is None:
        return None
    m = _mesure(sujet["principale"])
    s, f = donnees.serie(m, axe, ordres), _format(m)
    if len(s) < 2 or s.max() == s.min():
        return None
    ensemble = donnees.valeur(m)
    suite = "" if m.cle == "arrivees" or ensemble is None else f" Ensemble du périmètre : {f(ensemble)}."
    return (f"<b>À retenir.</b> {m.libelle[:1].upper() + m.libelle[1:]} par {AXES[axe]} : le plus haut est <b>{s.idxmax()}</b> "
            f"({f(s.max())}), le plus bas <b>{s.idxmin()}</b> ({f(s.min())}).{suite}")


def construire(url, df, act, taux_niveaux, filtres, lib_filtres, periode, periodes, periodes_hist, ordres, dates, contexte, nominatif):
    """PDF du sujet `url`, ou None si le périmètre compte moins de GROUPE_MIN personnes."""
    sujet = SUJETS[url]
    don = Donnees(df, act, filtres, periode, periodes, periodes_hist)
    cur, hc = don.df[don.df["periode"] == don.per], don.tranche(EFFECTIF_COHORTE)
    mesures = [_mesure(c[2]) for c in sujet["chiffres"]]
    if min(len(don.tranche(m)) if not m.colonne else GROUPE_MIN for m in mesures) < GROUPE_MIN:
        return None
    perimetre = " · ".join(lib_filtres) if lib_filtres else "Tous les départements"
    un_dep = "departement" in filtres and not isinstance(filtres["departement"], list)
    axe = next(a for a in (["departement"] if not un_dep else []) + ["grade", "tranche_anciennete", "contrat"] if a not in filtres or
               (a == "departement" and not un_dep))
    departs_seuls = all(m.departs for m in mesures)
    date = (f"Cohorte {don.coh} : présents au {dates[don.coh]}, départs dans les 6 mois suivants" if departs_seuls else
            f"Situation au {dates[don.per]}")

    # --- chiffres clés
    tuiles = []
    for (icone, lib, _, filtre), m in zip(sujet["chiffres"], mesures):
        if any(c in filtres for c in filtre):            # « taux des femmes » dans un rapport déjà limité aux femmes
            continue
        v, avant = don.valeur(m, filtre), don.valeur(m, filtre, recul=1)
        if m.departs and not departs_seuls:
            lib += f" (cohorte {don.coh})"
        if v is None:
            tuiles.append((icone, "—", lib, "effectif insuffisant", None))
            continue
        texte, bon = _delta(v, avant, inverse=m.cle in INVERSES, points=m.format in ("pct", "pct2"))
        if m.cle not in INVERSES and m.cle not in ("performance", "engagement", "effectif", "arrivees"):
            bon = None                                   # ni bon ni mauvais en soi : âge, masse salariale, part de femmes…
        tuiles.append((icone, _format(m)(v), lib, texte, bon))

    # --- graphiques
    images = []
    for cle, a, titre in _axes_libres(sujet["graphes"], filtres if un_dep or "departement" not in filtres else
                                      {c: v for c, v in filtres.items() if c != "departement"}, don):
        m = _mesure(cle)
        s, f = don.serie(m, a, ordres), _format(m)
        if a == "periode":
            if len(s) > 1:
                images.append(_courbe(s, f"{titre} par période", f, hauteur=5.6))
        elif len(s) > 1 and s.any():                     # une seule barre ou que des zéros : le tableau suffit
            images.append(_barres_h(s, f"{titre} par {AXES[a]}", f, hauteur=5.6, trier=a not in ordres))
    if len(images) % 2:
        images.append(Spacer(1, 1))

    # --- tableau
    lignes = []
    if sujet["colonnes"]:
        ref = EFFECTIF_COHORTE if departs_seuls else moteur.PAR_CLE["effectif"]
        tailles = don.serie(ref, axe, ordres)
        tailles = tailles if axe in ordres else tailles.sort_values(ascending=False)
        for groupe, n in tailles.items():
            ligne = [groupe, nb(n)]
            for _, cle, filtre in sujet["colonnes"]:
                m = _mesure(cle)
                d = moteur._appliquer_filtres(don.tranche(m), filtre)
                d = d[d[axe].astype(str) == groupe]
                v = None if m.cle == "taux_depart" and len(d) < DEPARTS_MIN else don.calculer(m, d)
                ligne.append(_format(m)(v))
            lignes.append(ligne)

    # --- recommandations du sujet
    lib_axe = AXES[axe]
    actions = rapport.plan_action(cur, hc, don.act, taux_niveaux, axe, lib_axe) if len(hc) >= DEPARTS_MIN else []
    actions = [a for a in actions if sujet["actions"] is None or a["page"] in sujet["actions"]]

    # --- assemblage
    exporte = f"{datetime.now():%d/%m/%Y à %H:%M}"
    meta = {"titre_doc": f"{sujet['titre']} · TelcomCI · {don.coh if departs_seuls else don.per}", "auteur": contexte["utilisateur"],
            "couverture": False, "entete": sujet["titre"], "entete_sous": perimetre,
            "confidentialite": "Diffusion restreinte DRH" if nominatif else "Document de comité",
            "pied": f"TelcomCI · Pilotage RH · exporté le {exporte} par {contexte['utilisateur']}"}
    e = [Paragraph(sujet["titre"], S["titre"]), Paragraph(f"{date} · {perimetre}", S["sous"]),
         _tuiles_kpi(tuiles, colonnes=min(3, len(tuiles))), Spacer(1, 10)]
    phrase = _lecture(sujet, don, axe, ordres)
    if phrase:
        e += [_encadre(phrase), Spacer(1, 10)]
    for i in range(0, len(images), 2):
        e += [_deux(images[i], images[i + 1]), Spacer(1, 8)]
    if lignes:
        entetes = [lib_axe[:1].upper() + lib_axe[1:], "Effectif"] + [c[0] for c in sujet["colonnes"]]
        e.append(KeepTogether([Paragraph(f"Détail par {lib_axe}", S["h2"]),
                               _tableau(lignes, entetes, [17.6 / len(entetes)] * len(entetes))]))
    if actions:
        teintes = {"Haute": "#FBEAE5", "Moyenne": "#FFF4EB", "Basse": "#F4F4F4", "Cadre": "#F4F4F4"}
        e.append(KeepTogether([Spacer(1, 6), Paragraph("Actions recommandées", S["h2"]),
                               _tableau([[a["priorite"], a["constat"], a["action"], a["indicateur"]] for a in actions],
                                        ["Priorité", "Constat", "Action proposée", "Indicateur de suivi"], [2.1, 5.6, 6.1, 3.8],
                                        couleurs_lignes=[(i + 1, teintes[a["priorite"]]) for i, a in enumerate(actions)])]))
    elif sujet["actions"] is None:
        e.append(Paragraph("Aucune règle ne se déclenche sur ce périmètre.", S["corps"]))
    notes = [sujet.get("note", ""), f"Un tiret remplace les groupes de moins de {GROUPE_MIN} personnes"
             f" ({DEPARTS_MIN} pour un taux de départ)." if lignes or images else "",
             f"Les départs ne sont connus qu'à six mois : ils portent sur la cohorte {don.coh}."
             if not departs_seuls and don.coh != don.per and any(m.departs for m in mesures) else ""]
    e += [Spacer(1, 8), Paragraph(" ".join(x for x in notes if x), S["petit"])]
    buf = io.BytesIO()
    _Document(buf, meta).build(e)
    return buf.getvalue()

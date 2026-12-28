"""Moteur de questions libres de l'Assistant RH (sans IA externe).

Une question est décomposée en quatre morceaux :
  - la MESURE (effectif, taux de départ, salaire moyen, absentéisme…) ;
  - les FILTRES (département, grade, genre, contrat, ville, poste, âge, ancienneté, études) ;
  - la RÉPARTITION éventuelle (« par grade », « quel département… », « compare DEP04 et DEP06 ») ;
  - la PÉRIODE.
Ce que la question ne précise pas est complété par la question précédente (« et pour les femmes ? »), puis par la page
affichée (mesure principale, département, période). Un mot important non reconnu n'est jamais ignoré en silence.
Le calcul est fait sur les données du dashboard : aucune donnée ne sort de l'application.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import get_close_matches

import pandas as pd


def normaliser(texte):
    t = unicodedata.normalize("NFD", str(texte).lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.replace("’", "'")).strip()


# ---------------------------------------------------------------------------
# Mesures. L'ordre compte : la première mesure reconnue l'emporte.
# ---------------------------------------------------------------------------
@dataclass
class Mesure:
    cle: str
    libelle: str
    mots: list                    # débuts de mots (expressions régulières), cherchés dans la question normalisée
    calcul: object
    format: str
    departs: bool = False         # calculée sur les cohortes historiques (départ à 6 mois connu)
    actuel: bool = False          # connue seulement à la dernière date (scores du modèle)
    flux: bool = False            # événements d'un semestre : une année entière s'additionne
    page: str = ""
    colonne: str = ""             # colonne parfois vide : l'effectif annoncé ne compte que les valeurs connues
    definition: str = ""


def ecart_fh(d):
    """Écart de salaire moyen H − F, en part du salaire des hommes (au moins 5 personnes de chaque genre)."""
    h, f = (d.loc[d["genre"] == g, "salaire_mensuel"].dropna() for g in "MF")
    return (h.mean() - f.mean()) / h.mean() if min(len(h), len(f)) >= 5 else float("nan")


MESURES = [
    Mesure("nb_risque", "nombre de collaborateurs à risque élevé ou très élevé", [],
           lambda d: d["signale"].sum(), "n", actuel=True, page="anticipation",
           definition="collaborateurs classés « élevé » ou « très élevé » par le modèle, soit les 16 % de scores les plus "
                      "hauts. C'est un signal statistique à examiner, pas une prédiction individuelle."),
    Mesure("part_risque", "part de collaborateurs à risque élevé ou très élevé",
           ["risque", "susceptible", "vulnerable", "fragile"], lambda d: d["signale"].mean(), "pct", actuel=True,
           page="anticipation",
           definition="part des collaborateurs classés « élevé » ou « très élevé » par le modèle (les 16 % de scores les "
                      "plus hauts de l'entreprise). C'est un signal statistique, pas une prédiction individuelle."),
    Mesure("masse", "masse salariale mensuelle",
           ["masse", "cout salarial", "cout total", "budget", r"combien (?:ca )?coute", "coute",
            r"combien (?:on|nous|l'entreprise) (?:paye|paie|depense|verse)"],
           lambda d: d["salaire_mensuel"].sum(), "fcfa", page="salaires",
           definition="somme des salaires mensuels bruts du périmètre, en FCFA."),
    Mesure("nb_departs", "nombre de départs à 6 mois",
           [r"(?:combien|nombre|nb)\b.{0,30}\b(?:depart(?!ement)|partis?\b|parties\b|quitt|demission)"],
           lambda d: d["target"].sum(), "n", departs=True, flux=True, page="analyse-departs",
           definition="collaborateurs présents à la date de référence et partis dans les 6 mois suivants."),
    Mesure("taux_depart", "taux de départ à 6 mois",
           [r"depart(?!ement)", "turnover", "turn-over", "quitt", "partent", r"partis?\b", r"parties\b", "partir", "demission",
            r"perd(?:ent|u|ons)?\b", "fuite", "rotation", "attrition"],
           lambda d: d["target"].mean(), "pct", departs=True, page="analyse-departs",
           definition="part des collaborateurs présents à la date de référence qui sont partis dans les 6 mois suivants. Il "
                      "n'est connu que pour les cohortes historiques, jusqu'à 2024 S1."),
    Mesure("salaire_median", "salaire médian", [r"median"], lambda d: d["salaire_mensuel"].median(), "fcfa", page="salaires",
           definition="salaire mensuel brut qui partage l'effectif en deux : la moitié gagne moins, la moitié gagne plus."),
    Mesure("evolution_salaire", "évolution moyenne du salaire sur 12 mois",
           [r"augmentation", r"hausses? (?:de |des )?salai"],
           lambda d: d["taux_evolution_salaire"].mean(), "pct", page="salaires", colonne="taux_evolution_salaire",
           definition="variation moyenne entre le salaire mensuel actuel et celui d'il y a 12 mois, quand les deux sont connus."),
    Mesure("salaire", "salaire moyen", ["salaire", "salari(?:al|aux)", "remuneration", r"paye[es]*\b", r"paie\b", "gagne", "touche"],
           lambda d: d["salaire_mensuel"].mean(), "fcfa", page="salaires",
           definition="moyenne des salaires mensuels bruts, en FCFA."),
    Mesure("abs_non_just", "jours d'absence non justifiés, en moyenne sur 6 mois",
           ["non justifie", "injustifie", "non-justifie", "pas justifie"], lambda d: d["abs_non_just_6m"].mean(), "dec2",
           page="absences-departement",
           definition="nombre moyen de jours d'absence sans justificatif par collaborateur, sur les 6 derniers mois."),
    Mesure("jours_abs", "jours d'absence moyens sur 6 mois",
           [r"jours? d'?\s?absence", "nombre de jours", "combien de jours", r"combien d'absence", r"nombre d'absence"],
           lambda d: d["jours_abs_6m"].mean(), "dec", page="absences-departement",
           definition="nombre moyen de jours d'absence par collaborateur sur les 6 mois précédant la date de référence."),
    Mesure("absenteisme", "taux d'absentéisme", ["absent", "absence", "malad"],
           lambda d: d["taux_absenteisme"].mean(), "pct2", page="absenteisme",
           definition="jours d'absence sur 6 mois ÷ 130 jours ouvrés, en moyenne sur les collaborateurs."),
    Mesure("arrivees", "nombre d'arrivées", ["arrive", r"(?:a|ont|avons|avez) (?:\w+ )?engage", "recrut", "embauch", "nouveaux", "nouvelles", "entrees"],
           lambda d: d["arrivee"].sum(), "n", flux=True, page="arrivees",
           definition="collaborateurs embauchés dans les 6 mois précédant la date de référence."),
    Mesure("performance", "note de performance moyenne", ["performan", "evaluation", r"notes?\b"],
           lambda d: d["performance_actuelle"].mean(), "dec2", page="performance", colonne="performance_actuelle",
           definition="moyenne de la dernière évaluation connue, notée sur 5. Les évaluations manquantes ne sont pas comptées."),
    Mesure("engagement", "engagement moyen", ["engage", "motiv", "implication", "satisf"],
           lambda d: d["engagement_actuel"].mean(), "dec2", page="performance", colonne="engagement_actuel",
           definition="moyenne du dernier score d'engagement connu. Les scores manquants ne sont pas comptés."),
    Mesure("age", "âge moyen", [r"ages?\b", r"agee?s?\b"], lambda d: d["age"].mean(), "dec", page="demographie",
           definition="âge moyen des collaborateurs à la date de référence."),
    Mesure("anciennete", "ancienneté moyenne (ans)", ["anciennete"], lambda d: d["anciennete"].mean(), "dec",
           page="demographie", definition="nombre moyen d'années écoulées depuis l'embauche."),
    Mesure("effectif", "effectif", ["effectif", "combien", "nombre", r"nb\b"], lambda d: len(d), "n", page="demographie",
           definition="nombre de collaborateurs présents à la date de référence."),
]
PAR_CLE = {m.cle: m for m in MESURES}
PAR_CLE["ecart_fh"] = Mesure(
    "ecart_fh", "écart de salaire moyen hommes − femmes", [], ecart_fh, "pct", page="equite-salariale",
    definition="(salaire moyen des hommes − salaire moyen des femmes) ÷ salaire moyen des hommes. Positif : les hommes "
               "gagnent plus. L'écart brut ne tient pas compte du grade ; la page Équité salariale compare à grade égal.")
# mots qui, seuls, ne disent pas ce qu'il faut compter : « combien de formations » n'est pas un effectif
GENERIQUES = r"(?<![a-z])(?:combien|nombre|nb)\b"

# Répartitions : libellé affiché, colonne, mots déclencheurs
REPARTITIONS = [
    ("département", "departement", ["departement", "service", "direction", "dep"]),
    ("grade", "grade", ["grade", "niveau hierarchique", "echelon"]),
    ("période", "periode", ["periode", "semestre", "annee", "an", "date"]),
    ("genre", "genre", ["genre", "sexe"]),
    ("contrat", "contrat", ["type de contrat", "contrat"]),
    ("ville", "ville_affectation", ["ville", "site", "region", "localisation"]),
    ("poste", "poste", ["poste", "metier", "fonction"]),
    ("tranche d'âge", "tranche_age", ["tranche d'age", "tranche d'ages", "classe d'age", "age"]),
    ("ancienneté", "tranche_anciennete", ["tranche d'anciennete", "anciennete"]),
    ("génération", "generation", ["generation"]),
    ("niveau d'études", "niveau_etude", ["niveau d'etude", "diplome", "etude"]),
    ("catégorie de performance", "categorie_perf", ["categorie de performance", "performance", "evaluation"]),
]
LIB_COL = {col: lib for lib, col, _ in REPARTITIONS}
PLURIELS = {"departement", "grade", "contrat", "ville_affectation", "poste", "generation"}

BORNES_AGE = [("<25", 0, 25), ("25-29", 25, 30), ("30-34", 30, 35), ("35-39", 35, 40), ("40-44", 40, 45),
              ("45-49", 45, 50), ("50+", 50, 99)]
BORNES_ANC = [("<1 an", 0, 1), ("1-2 ans", 1, 2), ("2-3 ans", 2, 3), ("3-5 ans", 3, 5), ("5 ans +", 5, 99)]

# Mots courants sans effet sur le calcul. Tout autre mot inconnu est signalé (ou fait renoncer à répondre).
MOTS_NEUTRES = set("""a actuel actuelle actuellement actuels affiche affichee afin ai aient ainsi alors annee annees ans apres as assez
au aucun aujourd'hui aura aussi autre autres aux avant avec avez avoir avons baisse baissent baisser beaucoup besoin bien boite
calcul calcule calculer car ce ceci cela celle celles celui ces cet cette ceux chaque chez chiffre chiffres cher combien comme comment
comparaison comparatif compare comparer comparez compter concernant connaitre courbe cours dans de debut depuis des dernier derniere
derniers dernieres deux deuxieme difference differences dire dis dit dites diminue diminuer dois donc donne donner donnez dont du eleve elevee
elevees eleves elle elles en encore ensemble ensuite entre entreprise es est et etait etaient ete etes etre eu eux evolue evoluer
evolution evolutions existe fait faire faut faible faibles fin font fort forte fortes forts general generale global globale globalement
grand grande graphique hausse haut haute hauts hier historique ici il ils indicateur indique indiquer inferieur jusqu'a je juste l'entreprise la
laquelle le lequel les lesquels leur leurs lui l'ensemble ma maintenant mais maximum me meilleur meilleure meme mes mien mieux minimum moi moins mois
mon monte montre montrer montrez moyen moyenne moyennes moyens ne nettement ni niveau niveaux nombre non nos notre nous nouveau on ont
ou oui par parmi part pas passe pendant petit peu peut peux plus plusieurs pour pourcentage pourquoi pouvez premier premiere premiers
pres present presente presents prochain progresse progresser progression proportion puis quand quel quelle quelles quels qu'en qu'est-ce que qui
quoi rang rapport reel repartition repartir represente representent sa sans savoir se second selon semestre semestres sera ses si situation soit sommes son sont
sort sous souvent stp suis suit suivant superieur sur svp ta tableau tandis taux te tel telle temps tendance tes ton top toujours total totale tous tout
toute toutes travaille travaillent tres trois troisieme trop trouve tu un une uns valeur valeurs va variation varie vers veux voir vont vos votre voudrais vous
vraiment vu y stat stats kpi kpis bas basse gros grosse pire pires etat classement classe classer plait donnees telcomci societe statistique statistiques comporte compte comptent""".split())
MOTS_PERSONNES = ["collaborat", "salarie", "employe", "personne", "gens", "agent", "travailleur", "membre", "effectif", "homme", "femme",
                  "masculin", "feminin", "cadre", "jeune", "senior", "monde"]
MOTS_DOMAINE = ["salaire", "salariale", "salaires", "remuneration", "absence", "absences", "absenteisme", "turnover", "departement",
                "departements", "depart", "departs", "performance", "performances", "engagement", "anciennete", "effectif", "effectifs",
                "ville", "villes", "grade", "grades", "genre", "contrat", "contrats", "poste", "postes", "generation", "femmes",
                "femme", "hommes", "homme", "cadres", "cadre", "risque", "arrivees", "recrutement", "recrutements", "embauches",
                "mediane", "median", "masse", "moyenne", "moyen", "semestre", "periode", "evolution", "pourcentage", "proportion",
                "rapport", "exporter", "telecharger", "statistiques", "collaborateurs", "employes", "salaries", "demission", "demissions", "doctorat", "justifiees", "repartition",
                "comparer", "compare", "combien", "nombre", "resume", "abidjan", "bouake", "korhogo", "yamoussoukro"]


@dataclass
class Requete:
    type: str = "calcul"              # calcul, part, definition, resume, catalogue, message, individu, export, inconnu
    cle: str = ""                     # catalogue / message : réponse visée ; individu : identifiant
    mesure: Mesure | None = None
    filtres: dict = field(default_factory=dict)            # colonne -> valeur ou liste de valeurs
    libelles: dict = field(default_factory=dict)           # colonne -> libellé affiché
    propres: set = field(default_factory=set)              # colonnes demandées par la question (et non par la page)
    numerateur: dict = field(default_factory=dict)         # « part de X » : le filtre X
    lib_numerateur: str = ""
    repartition: tuple | None = None                       # (libellé, colonne)
    sens: str = ""                                         # « max », « min » ou «  »
    top: int | None = None
    seuil: tuple | None = None                             # (« > » ou « < », valeur) : « plus de 10 % »
    comparaison: bool = False
    periode: str | None = None
    plage: tuple | None = None                             # (première, dernière) période pour une évolution
    annee: str | None = None                               # année entière demandée
    generique: bool = False                                # « combien » sans objet reconnu : effectif supposé
    inconnus: list = field(default_factory=list)
    remarques: list = field(default_factory=list)
    tableau: object = None                                 # résultat calculé, pour le téléchargement
    sujet: str = ""                                        # export : page visée par le rapport (« rapport sur l'absentéisme »)

    @property
    def libelles_filtres(self):
        return [self.libelles[c] for c in self.filtres if c in self.libelles]


# ---------------------------------------------------------------------------
# Lecture de la phrase
# ---------------------------------------------------------------------------
def _singulier(t):
    return " ".join(m[:-1] if len(m) > 3 and m[-1] in "sx" else m for m in t.split())


def _connu(mot, lexique):
    return (mot in MOTS_NEUTRES or mot in lexique or mot.rstrip("sx") in lexique
            or any(mot.startswith(p) for p in MOTS_PERSONNES + ["augment", "baiss", "diminu", "progress", "evolu"])
            or any(re.match(m, mot) for me in MESURES for m in me.mots if " " not in m and "\\b.{" not in m
                   and not mot.startswith("departe"))
            or any(mot.rstrip("s") == w for _, _, mots in REPARTITIONS for x in mots for w in x.split()))


def _mots(t):
    """Mots porteurs de sens : apostrophes et traits d'union séparés, mots de moins de 3 lettres ignorés."""
    t = re.sub(r"\b(?:qu|l|d|s|n|c|j|m|t|jusqu|lorsqu|puisqu)'", " ", t)
    t = re.sub(r"-(?:t-)?(?:il|elle|ils|elles|on|nous|vous|tu|je|moi|ce|la|le|les)\b", " ", t)
    return [m for m in re.findall(r"[a-z0-9]+(?:\+\d?)?", t) if len(m) > 2 or m.isdigit()]


def corriger(t, lexique):
    """Fautes de frappe : un mot inconnu très proche d'un mot du domaine est remplacé (« turnovr » → « turnover »)."""
    for mot in set(_mots(t)):
        if len(mot) >= 4 and not mot.isdigit() and not _connu(mot, lexique):
            proche = get_close_matches(mot, MOTS_DOMAINE, 1, cutoff=0.85)
            if proche:
                t = re.sub(rf"\b{re.escape(mot)}\b", proche[0], t)
    return t


SALUTATIONS = r"bonjour|bonsoir|salut|hello|coucou|hey|bjr|slt"
AIDE = (r"\b(?:aide|aidez|aider)\b(?!.*\b(?:taux|salaire|effectif))|que (?:sais|peux|pouvez|savez)[- ](?:tu|vous)|"
        r"(?:tu|vous) (?:sais|peux|pouvez|savez) (?:faire|repondre)|comment (?:ca marche|t'utiliser|vous utiliser)|"
        r"qui es[- ]tu|quelles questions")
DEFINITION = (r"\bc(?:'est)? (?:quoi|koi)|qu'est[- ]ce (?:que|qu')|qu'entend|que (?:veut|veulent) dire|que signifi|signifie quoi|definition|defini[srt]|"
              r"comment (?:est|sont|se|on|as|avez)?[- ]?(?:tu |vous |ce )?(?:calcul|mesur)")
RESUME = (r"\bresum|synthese|chiffres? cles?|points? cles?|a retenir|que retenir|explique[rz]?[- ](?:moi )?(?:cette|la|ce)|"
          r"cette page|que (?:montre|dit|disent)|interpret|analyse[rz]?[- ](?:moi )?(?:cette|la|ces|ce)\b|commente|l'essentiel")
# « stats », « donne-moi des chiffres » : sans mesure précise, l'essentiel de la page
STATS = r"\b(?:stats?|statistiques?|kpis?|indicateurs?|(?:des|les|quelques) chiffres)\b"
# « par rapport à » n'est pas une demande de rapport
EXPORT = (r"\bexport|\btelecharg|\bpdf\b|\bexcel\b|\bxlsx?\b|\bcsv\b|\bclasseur|\bimprim|\bbilan\b|"
          r"(?<!par )\brapports?\b(?! (?:a|au|aux|avec|entre)\b)")
# rapport complet (bilan semestriel), et sujets qu'un rapport peut viser sans nommer une mesure
BILAN = r"\bbilan\b|\bcomplet|\bglobal|\bgeneral|\bsemestriel|\brapports? (?:pdf )?rh\b|\btout(?:es)? les pages\b"
SUJETS_RAPPORT = [
    ("recommandations", r"recommand|plan d'action|\bactions?\b"),
    ("equite-salariale", r"equite|egalite|inegalite|ecarts? (?:de |des )?(?:salai|remuner)|\b[hf] ?/ ?[hf]\b"),
    ("diversite", r"diversite|parite|mixite|feminisation"),
    ("demographie", r"demograph|pyramide|effectif"),
    ("tendances", r"tendance|historique|evolution"),
    ("caracteristiques-departs", r"profils? des depart|qui part"),
    ("vue-ensemble", r"vue d'ensemble"),
]
CATALOGUE = [
    ("cout_depart", r"\bcoute?\w*\b.*\b(?:depart|turnover|demission)|simul"),
    ("actions", r"recommand|que faire|quoi faire|quelles? (?:sont les )?(?:action|mesure|priorite)s?\b|conseil(?!l)|"
                r"comment (?:reduire|ameliorer|baisser|limiter|eviter|retenir|fideliser)|plan d'action"),
    ("modele", r"\b(?:fiab|precis|auc\b|modele|algorithme)|comment .*(?:risque|score).*calcul"),
    ("qualite", r"qualite (?:des|de la|du) |donnees? manquant|valeurs? manquant|anomalie|aberrant|non renseigne"),
    ("priorites", r"\bqui\b.*\b(?:partir|quitter|risque|accompagner|retenir|depart)|accompagn|en priorite|retenir|fidelis"),
    ("recrutements", r"compens|recrut\w* .*\bdepart|remplac"),
    ("profils", r"(?:pourquoi|cause|raison|facteur|motif).*(?:part|depart|quitt|demission|turnover)|"
                r"(?:part|depart|quitt|demission|turnover).*(?:pourquoi|cause|raison|facteur|motif)|quels? profils?\b"),
]


def _filtres(t, df):
    """Filtres reconnus : liste (position, colonne, valeur, libellé, comparaison) et phrase sans ces morceaux."""
    trouves, reste = [], t

    def note(m, col, val, lib, comparaison=False, retirer=True):
        nonlocal reste
        trouves.append((m.start(), col, val, lib, comparaison))
        if retirer:
            reste = reste[:m.start()] + " " * (m.end() - m.start()) + reste[m.end():]

    # départements
    deps, connus, premier = [], set(df["departement"].astype(str)), None
    for m in re.finditer(r"\bdep(?:artements?)?\s*((?:0?\d{1,2})(?:\s*(?:,|et|ou|vs|contre|/)\s*(?:le |du )?0?\d{1,2}\b(?!\s*ans))*)", t):
        for n in re.findall(r"\d{1,2}", m.group(1)):
            if f"DEP{int(n):02d}" in connus and f"DEP{int(n):02d}" not in deps:
                deps.append(f"DEP{int(n):02d}")
                premier = premier or m
        reste = reste[:m.start()] + " " * (m.end() - m.start()) + reste[m.end():]
    if deps:
        trouves.append((premier.start(), "departement", deps if len(deps) > 1 else deps[0], " et ".join(deps), len(deps) > 1))
    # grades
    m = re.search(r"\bg\s?[1-5]\b", t) or re.search(r"\bgrades? [1-5]\b", t)
    if m:
        gr = sorted({f"G{g}" for g in re.findall(r"\bg(?:rades?)?\s?([1-5])\b", t)})
        note(m, "grade", gr, " et ".join(gr), len(gr) > 1)
        reste = re.sub(r"\bg(?:rades?)?\s?[1-5]\b", lambda x: " " * len(x.group()), reste)
    else:
        m = re.search(r"\bnon[- ]cadres?\b", t)
        if m:
            note(m, "grade", ["G1", "G2", "G3"], "non-cadres (G1 à G3)")
        else:
            m = re.search(r"\bcadres?\b", t)
            if m:
                note(m, "grade", ["G4", "G5"], "cadres (G4-G5)")
    # contrat et genre : les deux valeurs citées = comparaison
    for col, a, b in [("contrat", ("cdi", "CDI", "CDI"), ("cdd", "CDD", "CDD")),
                      ("genre", (r"(?:femmes?|feminin\w*|feminisation|parite)", "F", "femmes"),
                       (r"(?:hommes?|masculin\w*)", "M", "hommes"))]:
        ma, mb = re.search(rf"\b{a[0]}\b", t), re.search(rf"\b{b[0]}\b", t)
        if ma and mb:
            trouves.append((min(ma.start(), mb.start()), col, None, "", True))
        elif ma or mb:
            m, v = (ma, a) if ma else (mb, b)
            note(m, col, v[1], v[2])
    # villes et postes (valeurs des données)
    villes = []
    for v in sorted(df["ville_affectation"].dropna().astype(str).unique()):
        m = v != "Non renseigné" and re.search(rf"\b{re.escape(normaliser(v)).replace(chr(92) + '-', '[- ]')}\b", t)
        if m:
            villes.append((m, v))
            reste = reste[:m.start()] + " " * (m.end() - m.start()) + reste[m.end():]
    if villes:
        noms = [v for _, v in villes]
        trouves.append((villes[0][0].start(), "ville_affectation", noms if len(noms) > 1 else noms[0], " et ".join(noms), len(noms) > 1))
    ts = _singulier(t)
    for v in sorted(df["poste"].dropna().astype(str).unique(), key=len, reverse=True):
        vs = _singulier(normaliser(v))
        if re.search(rf"\b{re.escape(vs)}\b", ts):
            motif = r"\s+".join(re.escape(x) + "[sx]?" for x in vs.split())
            m = re.search(rf"\b{motif}\b", t)
            if m:
                note(m, "poste", v, v)
                break
    # études
    m = re.search(r"\bbac\s?\+?\s?([235])\b", t) or re.search(r"\b(?:doctorats?|docteurs?|doctorants?)\b", t)
    if m:
        v = f"Bac+{m.group(1)}" if m.re.groups else "Doctorat"
        note(m, "niveau_etude", v, v)
    # âge et ancienneté : « moins de 30 ans » est un âge, « moins de 3 ans » une ancienneté
    t2 = re.sub(r"\bun an\b", "1 an ", t)
    fin = r"(?: ans?)?(?: et (?:plus|moins))?(?: d'(?:anciennete|age|experience))?"
    for motif in (rf"\b(moins d[e']|plus d[e']|au moins|au dela de) ?(\d{{1,2}})(?! ?0 ?0){fin}\b",
                  rf"\bentre (\d{{1,2}}) (?:ans )?et (\d{{1,2}}){fin}\b", rf"\b(\d{{1,2}})\s?(?:-|a)\s?(\d{{1,2}}) ans{fin}\b",
                  r"\b(\d{1,2}) ans et (plus|moins)\b", r"([<>])\s?(\d{1,2})\b(?: ans?)?"):
        m = re.search(motif, t2)
        if not m:
            continue
        a, b = m.groups()
        if a.isdigit() and b.isdigit():
            bas, haut, lib = int(a), int(b), f"{a} à {b} ans"
        else:
            n = int(b if b.isdigit() else a)
            mot = a if b.isdigit() else b
            bas, haut = (0, n) if mot in ("moins de", "moins d'", "moins", "<") else (n, 99)
            lib = f"moins de {n} an{'s' if n > 1 else ''}" if bas == 0 else f"{n} ans et plus"
        bornes, col = (BORNES_AGE, "tranche_age") if max(bas, haut if haut < 99 else 0) >= 18 else (BORNES_ANC, "tranche_anciennete")
        vals = [k for k, x, y in bornes if x >= bas and (y <= haut + (1 if a.isdigit() and b.isdigit() and col == "tranche_age" else 0)
                                                         or haut == 99)]
        if vals:
            note(m, col, vals if len(vals) > 1 else vals[0], lib + (" d'ancienneté" if col == "tranche_anciennete" else ""))
        break
    else:
        m = re.search(r"\bjeunes?\b", t)
        if m:
            note(m, "tranche_age", "<25", "moins de 25 ans")
        m = re.search(r"\bseniors?\b", t)
        if m:
            note(m, "tranche_age", "50+", "50 ans et plus")
    return sorted(trouves, key=lambda x: x[0]), reste


def _periodes(t, r, periodes):
    """Périodes citées ; renvoie la phrase sans ces morceaux."""
    vues = []
    ordinal = {"1": "1", "2": "2", "premier": "1", "second": "2", "deuxieme": "2", "dernier": "2"}

    def ajoute(an, sem):
        if f"{an} S{sem}" in periodes:
            vues.append(f"{an} S{sem}")
        else:
            r.remarques.append(f"Les données vont de {periodes[0]} à {periodes[-1]} : pas de {an} S{sem}.")
        return " "
    t = re.sub(r"\b(20\d\d)\s?-?s\s?([12])\b", lambda m: ajoute(m[1], m[2]), t)
    t = re.sub(r"\bs\s?([12])\s(20\d\d)\b", lambda m: ajoute(m[2], m[1]), t)
    t = re.sub(r"\b(1|2|premier|second|deuxieme|dernier)(?:er|e|eme|nd)? semestre (?:de |d'|en )?(?:l'annee )?(20\d\d)\b",
               lambda m: ajoute(m[2], ordinal[m[1]]), t)
    depuis = re.search(r"\b(?:depuis|a partir de)\s+(?:debut )?(20\d\d)?", t)
    annees = list(dict.fromkeys(re.findall(r"\b(20\d\d)\b", t)))
    t = re.sub(r"\b20\d\d\b", " ", t)
    for an in annees:
        cand = [p for p in periodes if p.startswith(an)]
        if cand:
            vues.append(cand[0] if depuis else cand[-1])
        else:
            r.remarques.append(f"Pas de données pour {an} : elles vont de {periodes[0]} à {periodes[-1]}.")
    if re.search(r"\b(?:semestre precedent|precedent semestre)\b", t):
        vues.append(periodes[-2])
    elif re.search(r"\b(?:l'an dernier|l'annee derniere|annee precedente|l'an passe|l'annee passee|il y a (?:un|1) an)\b", t):
        vues.append(periodes[-3])
    if depuis and vues:
        r.plage = (min(vues), periodes[-1])
    elif len(set(vues)) > 1:
        r.plage = (min(vues), max(vues))
    elif vues:
        r.periode = vues[0]
        if len(annees) == 1:
            r.annee = annees[0]
    if r.plage:
        r.repartition = ("période", "periode")
    return re.sub(r"\b(?:premier|dernier|1er|2e|second|deuxieme) semestre\b|\bdernieres? (?:periode|annee)s?\b", " semestre ", t)


def _repartition(t):
    for lib, col, mots in REPARTITIONS:
        n = "(?:" + "|".join(re.escape(m) for m in mots) + ")s?"
        quel = r"" if col in ("tranche_age", "tranche_anciennete", "categorie_perf") else rf"|\bquel(?:le)?s? (?:est |sont )?(?:le |la |les )?{n}\b"
        if col == "tranche_age":
            quel = r"|\bquelles? tranches? d'age"
        if re.search(rf"\b(?:par|selon|suivant|chaque) (?:le |la |les |l')?(?:type de |niveau de )?{n}\b{quel}", t):
            return lib, col
        if col in PLURIELS:
            p = "(?:" + "|".join(re.escape(m) for m in mots if m != "dep") + ")s"
            if re.search(rf"\b(?:les|des|entre|quels|quelles|\d+)(?: \d+)?(?: premier\w*| dernier\w*)? {p}\b", t) \
                    and not re.search(rf"\btou(?:s|tes) les {p}\b", t):
                return lib, col
    return None


def epurer(question, df, periodes):
    """Question sans ses filtres, sa répartition ni sa période, que les règles lisent mieux que le modèle sémantique.

    « assiduité par grade au DEP04 » → « assiduite ». Le genre reste : il distingue l'écart salarial du salaire."""
    t = " " + re.sub(r"\s+", " ", re.sub(r"[?!.;:«»\"()]", " ", normaliser(question))) + " "
    genre = [(m.start(), m.end(), m.group()) for m in re.finditer(r"\b(?:femmes?|hommes?)\b", t)]
    _, reste = _filtres(t, df)
    for a, b, mot in genre:
        reste = reste[:a] + mot + reste[b:]
    reste = _periodes(reste, Requete(), periodes)
    noms = "|".join(re.escape(x) for _, _, ms in REPARTITIONS for x in ms)
    reste = re.sub(rf"\b(?:par|selon|suivant|chaque) (?:le |la |les |l')?(?:type de |niveau de )?(?:{noms})s?\b", " ", reste)
    vide = r"(?:\b(?:au|aux|a|a la|du|de|des|dans|chez|les|le|la|un|une|en|pour|dans le|dans la)\s+)+"
    reste = re.sub(rf"{vide}(?=\s|$)(?=\s{{2,}}|\s*$)", " ", reste)
    propre = re.sub(r"\s+", " ", reste).strip()
    return propre if len(propre) > 3 else normaliser(question)


def analyser(question, df, periodes, periodes_hist, contexte=None, precedente=None, lecture=None):
    """Transforme la phrase en requête structurée.

    contexte : réglages de la page affichée {"page", "mesure", "periode", "dep", "filtre": (colonne, valeur), "individu"}.
    precedente : requête précédente de la conversation, pour les questions de suite.
    lecture : mesure ou réponse du catalogue choisie par l'utilisateur après « Vouliez-vous dire… ? » ; elle l'emporte sur
        les mots de la question, dont on garde les filtres, la répartition et la période.
    """
    if lecture is not None and lecture not in PAR_CLE:
        return Requete("catalogue", lecture)
    ctx = contexte or {}
    postes = {_singulier(m) for p in df["poste"].dropna().unique() for m in normaliser(p).split()}
    villes = {m for v in df["ville_affectation"].dropna().unique() for m in re.split(r"[- ]", normaliser(v))}
    lexique = postes | villes | {"bac", "cdi", "cdd", "doctorat", "docteur", "dep", "non", "justifie", "justifiee", "justifies",
                                 "ecart", "inegalite", "egalite", "equite", "parite", "feminisation", "autre", "vs", "contre",
                                 "age", "ages", "jour", "jours", "cout", "salariale", "salarial"}
    t = " " + corriger(re.sub(r"[?!.;:«»\"()]", " ", normaliser(question)), lexique) + " "
    t = re.sub(r"\s+", " ", t)
    r = Requete()

    # --- salutations, aide, remerciements
    nu = "-" if lecture else re.sub(rf"\b(?:{SALUTATIONS})\b", "", t).strip(" ,")
    if not nu:
        return Requete("message", "bonjour")
    if re.fullmatch(r"(?:ok |super |tres bien |parfait |d'accord )*(?:merci\b.*|ok|super|parfait|d'accord)", nu):
        return Requete("message", "merci")
    export = lecture is None and re.search(EXPORT, t) is not None
    if lecture is None and not export and re.search(AIDE, t):
        return Requete("message", "aide")

    def demande(genre, cle=""):
        """Résumé ou export limité aux filtres cités dans la question."""
        cites = [x for x in trouves if x[2] is not None]
        return Requete(genre, cle, filtres={x[1]: x[2] for x in cites}, libelles={x[1]: x[3] for x in cites},
                       periode=r.periode or (r.plage[1] if r.plage else None), remarques=r.remarques)

    # --- identifiant d'un collaborateur, ou « son salaire » sur la fiche
    m = re.search(r"\b([a-z]{3}\d{6})\b", t)
    if m:
        return Requete("individu", m.group(1).upper())

    trouves, reste = _filtres(t, df)
    reste = _periodes(reste, r, periodes)
    if export:
        # « exporte ce résultat », « en Excel » juste après une réponse chiffrée : c'est elle que l'on veut
        reponse = re.search(r"\b(?:ca|cela|ceci|reponse|resultats?|tableau|graphique|csv|ce chiffre|ces chiffres)\b", t)
        complet = re.search(r"\brapports?\b|\bbilan\b|\bpdf\b|\bclasseur|\bcomplet", t)
        page = re.search(r"\bpages?\b", t)
        sujet = next((url for url, motif in SUJETS_RAPPORT if re.search(motif, reste)), "") or next(
            (me.page for me in MESURES if me.mots and any(re.search(rf"(?<![a-z]){mot}", reste) for mot in me.mots)), "")
        suivi = precedente is not None and precedente.tableau is not None and not (trouves or page or sujet)
        if not complet and (reponse or suivi):
            return Requete("export", "reponse")
        if re.search(r"\bexcel\b|\bxlsx?\b|\bclasseur|\bcsv\b", t):
            return demande("export", "excel")
        x = demande("export", "bilan" if re.search(BILAN, t) and not page else "pdf")
        x.sujet = sujet if x.cle == "pdf" else ""
        return x
    r.repartition = r.repartition or _repartition(reste)
    if r.repartition is None and re.search(r"\b(?:evolu|tendance|au fil|historique|dans le temps|courbe|augmente|baisse|diminue|"
                                           r"progress|depuis)", reste) and not re.search(r"augmentation", reste) and not r.periode:
        r.repartition = ("période", "periode")
    if re.search(r"\b(?:(?<!au )moins (?:de |d'|eleve)|le moins|la moins|les moins|plus (?:faible|bas|petit)|minimum|pire note)", reste):
        r.sens = "min"
    elif re.search(r"\b(?:le plus|la plus|les plus|plus (?:eleve|fort|haut|grand)|maximum|mieux|meilleur|pire|top)", reste):
        r.sens = "max"
    m = re.search(r"\btop (\d+)|\b(?:les|des) (\d+) (?:premier|departement|ville|poste|grade)|\b(\d+) premier", reste)
    if m:
        r.top = int(next(g for g in m.groups() if g))
        reste = reste[:m.start()] + re.sub(r"\d+", "", m.group()) + reste[m.end():]

    m = re.search(r"\b(plus|moins|superieure?s? a|inferieure?s? a|au moins|depass\w*) ?(?:de |d')?(\d+(?:[.,]\d+)?) ?%", reste)
    if m:
        r.seuil = ("<" if m[1].startswith(("moins", "infer")) else ">", float(m[2].replace(",", ".")) / 100)
        reste, r.sens = reste[:m.start()] + " " + reste[m.end():], ""

    # --- mesure
    t_mesure = reste
    if r.repartition:
        mots = "|".join(re.escape(x) for _, col, ms in REPARTITIONS if col == r.repartition[1] for x in ms)
        t_mesure = re.sub(rf"\b(?:par|selon|suivant|chaque) (?:le |la |les |l')?(?:type de |niveau de )?(?:{mots})s?\b|"
                          r"\bquelles? tranches? d'age\b", " ", reste)
    generique = False
    for me in MESURES:
        if any(re.search(rf"(?<![a-z]){mot}", t_mesure) for mot in me.mots):
            r.mesure = me
            generique = me.cle == "effectif" and "effectif" not in t_mesure
            break
    if r.mesure and r.mesure.cle == "part_risque" and re.search(GENERIQUES, t_mesure):
        r.mesure = PAR_CLE["nb_risque"]
    genres = [x for x in trouves if x[1] == "genre"]
    if (any(x[4] for x in genres) or re.search(r"egalite|equite|\bf ?/ ?h\b|\bh ?/ ?f\b", t)) \
            and re.search(r"ecart|inegalite|egalite|equite|difference|autant|(?:plus|moins) (?:\w+ )?que|\b[hf] ?/ ?[hf]\b", t) \
            and (r.mesure is None or r.mesure.cle in ("salaire", "salaire_median")):
        r.mesure = PAR_CLE["ecart_fh"]
        trouves = [x for x in trouves if x[1] != "genre"]
        if r.repartition and r.repartition[1] == "genre":
            r.repartition = None

    # --- mots importants non reconnus
    # un mot de poste resté seul (« clients ») n'a pas été reconnu comme poste : il est inconnu
    r.inconnus = [m for m in dict.fromkeys(_mots(reste)) if not _connu(m, lexique - postes)
                  and not re.search(rf"{RESUME}|{DEFINITION}", m)]

    if lecture:
        combien = re.search(GENERIQUES, t) is not None
        r.mesure = PAR_CLE[{"taux_depart": "nb_departs", "part_risque": "nb_risque"}.get(lecture, lecture) if combien else lecture]
        r.inconnus, generique = [], False
        if lecture == "ecart_fh":
            trouves = [x for x in trouves if x[1] != "genre"]

    # une année sans données, un lien entre deux mesures, ou un complément inconnu (« salaire de Konan ») : ne pas répondre à côté
    if any(x.startswith(("Pas de données", "Les données vont")) for x in r.remarques) and not (r.periode or r.plage):
        return Requete("inconnu", "periode", remarques=r.remarques)
    if lecture is None and re.search(r"\b(?:lien|relation|correl\w*|influence\w*|impact\w*|effet)\b", t):
        return Requete("inconnu", "lien")
    complement = [m for m in r.inconnus if re.search(rf"\b(?:de|du|des|d'|a|au|aux|chez|en|pour) ?(?:la |l'|le |les )?{re.escape(m)}\b", t)]

    # --- questions sans calcul libre : catalogue, définition, résumé
    for cle, motif in CATALOGUE:
        if lecture is None and re.search(motif, t) and not (cle in ("priorites", "profils") and trouves and "pourquoi" not in t):
            return Requete("catalogue", cle)
    if lecture is None and re.search(DEFINITION, t):
        if r.mesure and not generique:
            return Requete("definition", r.mesure.cle, mesure=r.mesure)
        if ctx.get("page") and not r.inconnus:
            return Requete("resume")
        return Requete("inconnu", inconnus=r.inconnus)
    if lecture is None and re.search(RESUME, t) and (r.mesure is None or "page" in t):
        return demande("resume")
    if lecture is None and re.search(STATS, t) and r.mesure is None and not r.repartition and not complement \
            and not re.search(r"\bparts?\b|pourcentage|proportion|%", t):
        return demande("resume")

    r.generique = generique

    # --- part de X (« pourcentage de CDD dans le DEP02 »)
    part = re.search(r"\bparts?\b|pourcentage|proportion|%|feminisation|parite", t)
    simples = [x for x in trouves if not x[4]]
    if part and simples and (r.mesure is None or generique):
        num = next((x for x in simples if x[0] >= part.start()), simples[0])
        r.type, r.mesure = "part", None
        r.numerateur, r.lib_numerateur = {num[1]: num[2]}, num[3]
        trouves = [x for x in trouves if x is not num]
        if r.repartition and r.repartition[1] == num[1]:
            r.repartition = None

    # --- filtres et comparaisons
    for _, col, val, lib, comparaison in trouves:
        if comparaison and r.repartition is None and (r.type == "calcul" or col != "genre"):
            r.repartition, r.comparaison = (LIB_COL[col], col), True
        if val is not None:
            r.filtres[col], r.libelles[col] = val, lib
            if r.repartition and r.repartition[1] == col and not comparaison:
                r.repartition = None
        r.propres.add(col)

    large = bool(re.search(r"\b(?:toute|ensemble de|dans|l') ?(?:l')?(?:entreprise|societe)\b|\bglobal|au total|tous les departements|"
                           r"\bpartout\b", t))
    suite = bool(re.match(r" (?:et|mais|chez|pareil|idem|meme chose|pour les|uniquement|seulement)\b", t)
                 or re.search(r"\b(?:leurs?|ceux-ci|parmi eux|parmi elles)\b", t))

    # --- fiche affichée : « quel est son salaire ? »
    if ctx.get("individu") and not r.filtres and not r.repartition and not large and not r.inconnus \
            and (re.search(r"\b(?:son|sa|ses|il|elle|lui|ce collaborateur|cette personne)\b", t) or r.mesure is None):
        return Requete("individu", ctx["individu"], mesure=r.mesure)

    # --- ce qui manque : question précédente, puis page affichée
    rien = r.mesure is None and r.type == "calcul"
    if complement or (r.inconnus and (rien or generique)):
        return Requete("inconnu", inconnus=r.inconnus)
    if precedente is not None and precedente.type in ("calcul", "part") and (suite or rien):
        if rien:
            r.type, r.mesure = precedente.type, precedente.mesure
            r.numerateur, r.lib_numerateur = dict(precedente.numerateur), precedente.lib_numerateur
            if r.type == "part" and set(r.numerateur) & r.propres:       # « part des femmes » puis « et des CDD ? »
                col = next(iter(set(r.numerateur) & r.propres))
                if r.filtres.get(col):
                    r.numerateur, r.lib_numerateur = {col: r.filtres.pop(col)}, r.libelles.pop(col)
        for col in precedente.propres:
            if col in precedente.filtres and col not in r.propres and not large and not (r.repartition and r.repartition[1] == col):
                r.filtres[col], r.libelles[col] = precedente.filtres[col], precedente.libelles[col]
                r.propres.add(col)
        if r.repartition is None and precedente.repartition and not precedente.comparaison \
                and precedente.repartition[1] not in r.filtres and not (r.periode and precedente.repartition[1] == "periode"):
            r.repartition, r.plage = precedente.repartition, precedente.plage
        if r.periode is None and r.plage is None:
            r.periode = precedente.periode
    elif rien:
        cle = ctx.get("mesure")
        utile = r.filtres or r.repartition or r.periode or r.sens or large or re.search(r"\btaux\b|\bmoyenne?\b|\becart\b|\bvaleur", t)
        if cle and utile:
            r.mesure = PAR_CLE[cle]
        elif r.repartition and r.repartition[1] != "periode" and "repartition" in t:
            r.mesure = PAR_CLE["effectif"]
        else:
            return Requete("inconnu", inconnus=r.inconnus)
    if r.sens and r.repartition is None and not r.filtres and r.type == "calcul" and not suite \
            and re.search(r"\b(?:ou|qui|lequel|laquelle)\b", t):
        r.repartition = ("département", "departement")
        r.remarques.append("J'ai comparé les départements ; précisez « par grade », « par ville »… pour une autre comparaison.")
    if "pourquoi" in t:
        r.remarques.append("Les données montrent où et chez qui le phénomène est plus marqué, pas ses causes.")

    if r.sens and r.repartition is None:                 # « quel est le pire département ? »
        for lib, col, mots in REPARTITIONS:
            if col in PLURIELS and re.search(rf"\b(?:{'|'.join(mots)})\b", reste):
                r.repartition = (lib, col)
                break
    if r.sens and r.repartition is None and not r.filtres and not r.comparaison and not suite and r.type == "calcul":
        return Requete("inconnu", "groupe", mesure=r.mesure)

    # --- réglages de la page
    if not large:
        col_rep = r.repartition[1] if r.repartition else None
        ajouts = [("departement", ctx["dep"], ctx["dep"])] if ctx.get("dep") not in (None, "Tous") else []
        if ctx.get("filtre"):
            ajouts.append((*ctx["filtre"], ctx["filtre"][1]))
        for col, val, lib in ajouts:
            if col not in r.filtres and col not in r.propres and col != col_rep and col not in r.numerateur:
                r.filtres[col], r.libelles[col] = val, lib
    if r.periode is None and r.plage is None and (not r.repartition or r.repartition[1] != "periode"):
        p = ctx.get("periode")
        dernieres = (periodes[-1], periodes_hist[-1] if r.mesure and r.mesure.departs else periodes[-1])
        if p and p not in dernieres and not (r.mesure and r.mesure.actuel):
            r.periode = p
    if r.mesure and r.mesure.cle in ("part_risque", "nb_risque") and r.repartition and r.repartition[1] == "periode":
        r.repartition = r.plage = None
        r.remarques.append("Le niveau de risque n'est calculé qu'à la dernière date : pas d'évolution disponible.")
    return r


# ---------------------------------------------------------------------------
# Calcul
# ---------------------------------------------------------------------------
def _appliquer_filtres(d, filtres):
    for col, val in filtres.items():
        d = d[d[col].astype(str).isin(val)] if isinstance(val, list) else d[d[col].astype(str) == val]
    return d


def calculer(r, df, periodes, periodes_hist, ordres):
    """Renvoie un dict : valeur (ou série), effectifs, périodes utilisées, comparaison à l'entreprise.

    La fonction ne modifie pas la requête ; les précisions à afficher sont dans « remarques »."""
    if r.type == "part":
        col, val = next(iter(r.numerateur.items()))
        val = val if isinstance(val, list) else [val]
        # les valeurs non renseignées sortent du calcul : une part porte sur les personnes dont l'information est connue
        df = df[df[col].notna() & ~df[col].astype(str).isin(["Non renseigné", "nan"])]
        m = Mesure("part", f"part : {r.lib_numerateur}", [], lambda d, c=col, v=val: d[c].astype(str).isin(v).mean(), "pct")
    else:
        m = r.mesure
    remarques = []
    base = df[df["jeu"] == "historique"] if m.departs else df
    connues = periodes_hist if m.departs else periodes[-1:] if m.actuel else periodes
    per = r.periode
    if per and per not in connues:
        remarques.append(f"Les départs à 6 mois ne sont pas encore connus pour {per} : j'utilise la dernière cohorte connue "
                         f"({connues[-1]})." if m.departs else
                         f"Le niveau de risque n'est calculé qu'au {connues[-1]}.")
        per = None
    utilisees = [per or connues[-1]]
    if r.annee and per:
        if m.flux:            # une année civile : arrivées de S1 et S2 ; départs des cohortes S2 précédente et S1
            voulues = ([f"{int(r.annee) - 1} S2", f"{r.annee} S1"] if m.departs else [f"{r.annee} S1", f"{r.annee} S2"])
            utilisees = [p for p in voulues if p in connues] or utilisees
            if m.departs:
                remarques.append(f"Départs survenus en {r.annee}" + (" (second semestre seulement : pas de données avant)."
                                                                    if len(utilisees) == 1 else " (cohortes " + " et ".join(utilisees) + ")."))
        else:
            remarques.append(f"Pour l'année {r.annee}, j'ai pris la situation à la fin de {per}.")
    rep = r.repartition
    if m.colonne:
        base = base[base[m.colonne].notna()]
    d = _appliquer_filtres(base, r.filtres)
    if rep and rep[1] == "periode":
        if r.plage:
            d = d[(d["periode"] >= r.plage[0]) & (d["periode"] <= r.plage[1])]
            if r.plage[1] not in connues:
                remarques.append(f"Dernière cohorte connue pour les départs : {connues[-1]}.")
    else:
        d = d[d["periode"].isin(utilisees)]
    res = {"mesure": m, "periodes": utilisees, "n": len(d), "remarques": remarques}
    if rep:
        col = rep[1]
        g = d[d[col].notna() & ~d[col].astype(str).isin(["Non renseigné", "nan"])]
        cles = g[col].astype(str)
        serie = pd.Series({k: m.calcul(v) for k, v in g.groupby(cles)}, dtype=float)
        tailles = cles.value_counts()
        if col in ordres:
            serie = serie.reindex([x for x in ordres[col] if x in serie.index])
        serie = serie.dropna()
        res.update(serie=serie, tailles=tailles.reindex(serie.index))
    else:
        res["valeur"] = m.calcul(d) if len(d) else float("nan")
        if r.filtres:
            res["reference"] = m.calcul(base[base["periode"].isin(utilisees)])
    return res


EXEMPLES = [
    "Taux de départ des CDD par grade",
    "Compare le salaire moyen du DEP04 et du DEP06",
    "Quel pourcentage de femmes chez les cadres ?",
    "Absentéisme du DEP04 depuis 2022",
    "Top 3 des villes où le salaire est le plus élevé",
    "Âge moyen des ingénieurs réseau par département",
]

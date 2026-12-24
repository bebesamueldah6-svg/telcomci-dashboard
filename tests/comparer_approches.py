"""Mesure la compréhension des questions familières : règles, n-grammes, modèle multilingue allégé.

    python tests/comparer_approches.py                     # jeu de test interne (tests/questions_nlp.py)
    python tests/comparer_approches.py --croisee           # validation croisée sur la banque de phrases, plus sévère
    python tests/comparer_approches.py --questions tests/questions_externes.csv --detail

Le fichier CSV (séparateur « ; ») a deux colonnes : question;intention. Les intentions possibles sont les clés de
dashboard/phrases_assistant.py. Le jeu interne et la banque ont le même auteur : seules des questions d'utilisateurs
extérieurs donnent une mesure à présenter.
"""
import argparse
import ast
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE / "dashboard"), str(RACINE / "tests")]
import assistant as moteur  # noqa: E402
import nlp_assistant as nlp  # noqa: E402
from preparation import charger  # noqa: E402

EQUIVALENTS = {"nb_departs": "taux_depart", "nb_risque": "part_risque", "salaire_median": "salaire", "jours_abs": "absenteisme",
               "priorites": "part_risque"}
HS = nlp.HORS_SUJET


def donnees():
    """Table enrichie de app.py (fonction « donnees »), sans lancer Streamlit."""
    arbre = ast.parse((RACINE / "dashboard" / "app.py").read_text(encoding="utf-8"))
    f = next(n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "donnees")
    f.decorator_list = []
    espace = {"np": np, "pd": pd, "charger": charger}
    exec(compile(ast.Module([f], []), "app.py", "exec"), espace)
    return espace["donnees"]()[0]


def par_regles(questions, df):
    periodes, hist = sorted(df["periode"].unique()), sorted(df.loc[df["jeu"] == "historique", "periode"].unique())
    sorties, doutes = [], []
    for q in questions:
        r = moteur.analyser(q, df, periodes, hist)
        cle = HS if r.type == "inconnu" else r.cle if r.type == "catalogue" else r.mesure.cle if r.mesure else r.type
        sorties.append([] if cle == HS else [EQUIVALENTS.get(cle, cle)])
        doutes.append(bool(r.inconnus))
    return sorties, doutes


def par_ngrammes(questions):
    m = nlp.ngrammes().fit(*nlp.corpus())
    return [nlp.choisir(m.classes_, p)[0] for p in m.predict_proba(questions)], [0.0] * len(questions)


def par_modele(questions):
    comprendre = nlp.entrainer()
    lectures, confiances = zip(*(comprendre(q) for q in questions))
    return list(lectures), list(confiances)


def cascade(premiere, seconde, doutes):
    """La seconde couche sert si les règles n'ont rien trouvé, ou complète leur réponse si un mot leur a échappé (doute)."""
    return [a + [x for x in b if x not in a][:2] if a and d else a or b for a, b, d in zip(premiere, seconde, doutes)]


def bilan(sorties, attendus, confiances=None):
    vrais = [(s, a) for s, a in zip(sorties, attendus) if a != HS]
    hors = [s for s, a in zip(sorties, attendus) if a == HS]
    directes = [s[:1] == [a] for s, a, c in zip(sorties, attendus, confiances or []) if c >= nlp.SEUIL_SUR]
    return {"1re lecture juste": np.mean([s[:1] == [a] for s, a in vrais]),
            "bonne lecture proposée (3 max)": np.mean([a in s for s, a in vrais]),
            "hors sujet bien refusé": np.mean([not s for s in hors]) if hors else np.nan,
            "réponses directes": len(directes) / len(attendus) if confiances else np.nan,
            "directes justes": np.mean(directes) if directes else np.nan}


def afficher(lignes):
    print(pd.DataFrame(lignes).T.map(lambda v: "-" if pd.isna(v) else f"{v:.0%}").to_string())


def croisee():
    """Chaque phrase de la banque, écrite sans accents, est jugée par un classeur qui ne l'a pas vue (5 plis, 5 tirages)."""
    phrases, y = nlp.corpus()
    nues = [moteur.normaliser(p) for p in phrases]
    encodeur, phrases = nlp.Encodeur(), np.array(phrases, dtype=object)
    X, X_sans = encodeur(phrases), encodeur(nues)
    tirages = {"n-grammes": [], "modèle allégé": []}
    for k in range(5):
        sorties = {nom: [None] * len(y) for nom in tirages}
        for a, b in StratifiedKFold(5, shuffle=True, random_state=k).split(X, y):
            ngr = nlp.ngrammes().fit(phrases[a], y[a])
            noms, probas = nlp.apprendre(X[a], X_sans[a], y[a])
            for i, p, q in zip(b, ngr.predict_proba([nues[i] for i in b]), probas(X_sans[b])):
                sorties["n-grammes"][i], sorties["modèle allégé"][i] = nlp.choisir(ngr.classes_, p), nlp.choisir(noms, q)
        for nom, s in sorties.items():
            lectures, confiances = zip(*s)
            tirages[nom].append(bilan(lectures, y, list(confiances)))
    print(f"Validation croisée sur {len(y)} phrases, dont {(y == HS).sum()} hors sujet\n")
    afficher({nom: pd.DataFrame(t).mean().to_dict() for nom, t in tirages.items()})


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--croisee", action="store_true")
    a.add_argument("--questions")
    a.add_argument("--detail", action="store_true", help="affiche les erreurs de la cascade")
    o = a.parse_args()
    if o.croisee:
        return croisee()
    if o.questions:
        with open(o.questions, encoding="utf-8-sig") as f:
            jeu = [(x["question"], x["intention"].strip()) for x in csv.DictReader(f, delimiter=";") if x["question"].strip()]
        if not jeu:
            sys.exit("Le fichier ne contient encore aucune question.")
        inconnues = {i for _, i in jeu} - set(nlp.PHRASES)
        if inconnues:
            sys.exit(f"Intentions inconnues : {sorted(inconnues)}. Possibles : {sorted(nlp.PHRASES)}")
    else:
        from questions_nlp import QUESTIONS
        jeu = [(q, i) for q, i, _ in QUESTIONS]
    questions, attendus = [q for q, _ in jeu], [i for _, i in jeu]
    df = donnees()
    epurees = [moteur.epurer(q, df, sorted(df["periode"].unique())) for q in questions]
    (regles, doutes), (ngr, _), (mod, conf) = par_regles(questions, df), par_ngrammes(epurees), par_modele(epurees)
    finale = cascade(regles, mod, doutes)
    print(f"{len(jeu)} questions, dont {sum(i == HS for i in attendus)} hors sujet\n")
    afficher({"règles": bilan(regles, attendus), "n-grammes": bilan(ngr, attendus), "modèle allégé": bilan(mod, attendus, conf),
              "règles → n-grammes": bilan(cascade(regles, ngr, doutes), attendus), "règles → modèle allégé": bilan(finale, attendus)})
    if o.detail:
        for q, s, i in zip(questions, finale, attendus):
            if (i == HS and s) or (i != HS and i not in s):
                print(f"  {q}  →  {s or 'refus'}  (attendu : {i})")


if __name__ == "__main__":
    main()

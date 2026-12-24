"""Compare trois façons de comprendre une question familière : règles, n-grammes, modèle multilingue distillé.

    python tests/comparer_approches.py                     # règles et n-grammes
    pip install sentence-transformers
    python tests/comparer_approches.py --modeles           # + modèles distillés (téléchargement d'environ 500 Mo chacun)
    python tests/comparer_approches.py --modeles --questions tests/questions_externes.csv

Le fichier CSV (séparateur « ; ») a deux colonnes : question;intention. Les intentions possibles sont les clés de
dashboard/phrases_assistant.py. Tous les classeurs apprennent sur cette même banque et sont jugés sur les mêmes questions.
"""
import argparse
import ast
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE / "dashboard"), str(RACINE / "tests")]
import assistant as moteur  # noqa: E402
import nlp_assistant as nlp  # noqa: E402
from preparation import charger  # noqa: E402

MODELES = ["sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "intfloat/multilingual-e5-small"]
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


def par_regles(questions):
    df = donnees()
    periodes, hist = sorted(df["periode"].unique()), sorted(df.loc[df["jeu"] == "historique", "periode"].unique())
    sorties, doutes = [], []
    for q in questions:
        r = moteur.analyser(q, df, periodes, hist)
        cle = HS if r.type == "inconnu" else r.cle if r.type == "catalogue" else r.mesure.cle if r.mesure else r.type
        sorties.append([] if cle == HS else [EQUIVALENTS.get(cle, cle)])
        doutes.append(bool(r.inconnus))
    return sorties, doutes


def par_ngrammes(questions):
    propose = nlp.entrainer()
    return [propose(q) for q in questions]


def par_modele(nom, questions):
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(nom)
    prefixe = "query: " if "e5" in nom else ""
    phrases = [(p, c) for c, v in nlp.PHRASES.items() for p in v]
    X = m.encode([prefixe + p for p, _ in phrases], normalize_embeddings=True)
    clf = LogisticRegression(C=10, class_weight="balanced", max_iter=2000).fit(X, [c for _, c in phrases])
    P = clf.predict_proba(m.encode([prefixe + q for q in questions], normalize_embeddings=True))
    return [nlp.choisir(clf.classes_, p) for p in P]


def cascade(premiere, seconde, doutes=None):
    """La seconde couche sert si la première n'a rien trouvé, ou complète sa réponse si un mot lui a échappé (doute)."""
    doutes = doutes or [False] * len(premiere)
    return [a + [x for x in b if x not in a][:2] if a and d else a or b for a, b, d in zip(premiere, seconde, doutes)]


def bilan(sorties, attendus):
    vrais = [(s, a) for s, a in zip(sorties, attendus) if a != HS]
    hors = [s for s, a in zip(sorties, attendus) if a == HS]
    return {"1re lecture juste": sum(s[:1] == [a] for s, a in vrais) / max(len(vrais), 1),
            "bonne lecture proposée (3 max)": sum(a in s for s, a in vrais) / max(len(vrais), 1),
            "hors sujet bien refusé": sum(not s for s in hors) / len(hors) if hors else float("nan")}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--modeles", action="store_true")
    a.add_argument("--questions")
    a.add_argument("--detail", action="store_true", help="affiche les erreurs des n-grammes")
    o = a.parse_args()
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
    (regles, doutes), ngr = par_regles(questions), par_ngrammes(questions)
    lignes = {"règles": regles, "n-grammes": ngr, "règles → n-grammes": cascade(regles, ngr, doutes)}
    if o.modeles:
        for nom in MODELES:
            s = par_modele(nom, questions)
            court = nom.split("/")[1]
            lignes[court] = s
            lignes[f"règles → {court}"] = cascade(regles, s, doutes)
            lignes[f"règles → n-grammes → {court}"] = cascade(cascade(regles, ngr, doutes), s)
    print(f"{len(jeu)} questions, dont {sum(i == HS for i in attendus)} hors sujet\n")
    print(pd.DataFrame({k: bilan(v, attendus) for k, v in lignes.items()}).T.map(lambda v: f"{v:.0%}").to_string())
    if o.detail:
        for q, s, i in zip(questions, lignes["règles → n-grammes"], attendus):
            if (i == HS and s) or (i != HS and i not in s):
                print(f"  {q}  →  {s or 'refus'}  (attendu : {i})")


if __name__ == "__main__":
    main()

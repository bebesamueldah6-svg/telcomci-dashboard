"""Couche statistique de l'Assistant RH : n-grammes de caractères (TF-IDF) et régression logistique.

Elle n'intervient que lorsque les règles de assistant.py n'ont pas compris. Elle ne répond jamais seule : en validation croisée,
sa première réponse n'est pas assez sûre (voir tests/comparer_approches.py). Elle propose donc jusqu'à trois lectures
(« Vouliez-vous dire… ? ») et l'utilisateur choisit. Entraînée au démarrage sur phrases_assistant.py, sans téléchargement.
"""
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from assistant import normaliser
from phrases_assistant import PHRASES

HORS_SUJET = "hors_sujet"
SEUIL = 0.05              # probabilité minimale d'une lecture proposée (choisie par validation croisée)


def modele():
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
                         LogisticRegression(C=10, class_weight="balanced", max_iter=2000))


def corpus():
    return ([normaliser(p) for v in PHRASES.values() for p in v], np.array([c for c, v in PHRASES.items() for _ in v]))


def choisir(classes, probas, n=3, seuil=SEUIL):
    """Lectures à proposer, de la plus probable à la moins probable ; liste vide si la question semble hors sujet."""
    ordre = np.argsort(probas)[::-1]
    if classes[ordre[0]] == HORS_SUJET:
        return []
    return [str(classes[i]) for i in ordre if classes[i] != HORS_SUJET and probas[i] >= seuil][:n]


def entrainer():
    """Renvoie une fonction : question → lectures proposées."""
    m = modele().fit(*corpus())
    return lambda question: choisir(m.classes_, m.predict_proba([normaliser(question)])[0])

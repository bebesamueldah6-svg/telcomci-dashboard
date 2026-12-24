"""Couche sémantique de l'Assistant RH : elle prend le relais quand les règles de assistant.py n'ont pas compris.

Modèle : multilingual-e5-small (famille MiniLM multilingue, distillée ; licence MIT), réduit au français et à l'anglais et
compressé en entiers 8 bits (outils/alleger_modele.py) : 31 Mo, exécuté dans l'application, sans aucun envoi de données.
Chaque phrase devient un vecteur de sens ; une régression logistique, apprise sur phrases_assistant.py, reconnaît la demande.

  - confiance d'au moins SEUIL_SUR : l'assistant répond, en disant ce qu'il a compris ;
  - en dessous : il propose jusqu'à trois lectures (« Vouliez-vous dire… ? ») ;
  - question hors sujet : il refuse.

Si le modèle ne peut pas être chargé, des n-grammes de caractères le remplacent ; moins fiables, ils ne répondent jamais seuls.
Mesures : python tests/comparer_approches.py
"""
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from assistant import normaliser
from phrases_assistant import PHRASES

DOSSIER = Path(__file__).resolve().parent / "modele_e5"
HORS_SUJET = "hors_sujet"
SEUIL_SUR = 0.75          # réponse directe : environ 93 % de bonnes lectures en validation croisée
SEUIL_CHOIX = 0.05        # probabilité minimale d'une lecture proposée


class Encodeur:
    """Phrase → vecteur de sens (384 dimensions, norme 1)."""

    def __init__(self, dossier=DOSSIER):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.decoupe = Tokenizer.from_file(str(dossier / "tokenizer.json"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        self.session = ort.InferenceSession(str(dossier / "model.onnx"), options, providers=["CPUExecutionProvider"])
        self.entrees = {e.name for e in self.session.get_inputs()}

    def __call__(self, phrases):
        vecteurs = []
        for p in phrases:
            ids = np.array([self.decoupe.encode("query: " + p).ids[:128]], dtype=np.int64)
            entree = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
            v = self.session.run(None, {k: x for k, x in entree.items() if k in self.entrees})[0][0].mean(axis=0)
            vecteurs.append(v / np.linalg.norm(v))
        return np.array(vecteurs)


def corpus():
    return [p for v in PHRASES.values() for p in v], np.array([c for c, v in PHRASES.items() for _ in v])


def regression():
    return LogisticRegression(C=10, class_weight="balanced", max_iter=3000)


def centrer(vecteurs, moyenne):
    """Les vecteurs e5 sont tous proches les uns des autres : on retire leur part commune."""
    v = vecteurs - moyenne
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def ngrammes():
    return make_pipeline(TfidfVectorizer(preprocessor=normaliser, analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
                         regression())


def choisir(classes, probas, n=3):
    """(lectures à proposer, confiance de la première) ; liste vide si la question semble hors sujet."""
    ordre = np.argsort(probas)[::-1]
    if classes[ordre[0]] == HORS_SUJET:
        return [], 0.0
    return ([str(classes[i]) for i in ordre if classes[i] != HORS_SUJET and probas[i] >= SEUIL_CHOIX][:n], float(probas[ordre[0]]))


def apprendre(X, X_sans, classes):
    """Apprentissage sur chaque phrase avec et sans accents : les questions arrivent souvent sans."""
    tout = np.vstack([X, X_sans])
    moyenne = tout.mean(axis=0)
    m = regression().fit(centrer(tout, moyenne), np.concatenate([classes, classes]))
    return m.classes_, lambda V: m.predict_proba(centrer(V, moyenne))


def entrainer():
    """Renvoie une fonction : question → (lectures, confiance). Environ deux secondes, une seule fois par démarrage."""
    phrases, classes = corpus()
    try:
        encodeur = Encodeur()
        noms, probas = apprendre(encodeur(phrases), encodeur([normaliser(p) for p in phrases]), classes)
        return lambda q: choisir(noms, probas(encodeur([q]))[0])
    except Exception as erreur:                       # bibliothèque absente ou fichier illisible : l'assistant continue sans le modèle
        print(f"Assistant : modèle sémantique indisponible ({erreur!r}), n-grammes utilisés.")
        m = ngrammes().fit(phrases, classes)
        return lambda q: (choisir(m.classes_, m.predict_proba([q])[0])[0], 0.0)

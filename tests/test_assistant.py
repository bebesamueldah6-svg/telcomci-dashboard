"""Tests de l'Assistant RH (sans navigateur). Lancer depuis la racine du dépôt :  python -m pytest tests

1. compréhension : chaque question de questions_assistant.py donne la requête attendue ;
2. calcul : des réponses sont recalculées directement sur les données ;
3. confidentialité : le profil Direction n'obtient aucune donnée individuelle.
"""
import re
import sys
import time
from pathlib import Path

import pytest
import streamlit as st

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE / "dashboard"), str(RACINE / "tests")]
import questions_assistant as jeu  # noqa: E402


@pytest.fixture(scope="session")
def app():
    """Fonctions de app.py, chargées sans lancer la navigation (le bloc REGISTRE et la suite sont ignorés)."""
    fichier = RACINE / "dashboard" / "app.py"
    espace = {"__file__": str(fichier), "__name__": "app"}
    exec(compile(fichier.read_text(encoding="utf-8").split("\nREGISTRE = [")[0], str(fichier), "exec"), espace)
    return espace


def role(nom):
    st.session_state["utilisateur"] = {"identifiant": nom, "role": nom, "nom": nom, "depuis": time.time()}


def contexte(app, c):
    return dict(c, mesure=app["PAGES_ASSISTANT"][c["page"]][0]) if c else {}


@pytest.mark.parametrize("question,ctx,attendu", jeu.REGLAGE + jeu.CONTROLE + jeu.NOUVELLES)
def test_comprehension(app, question, ctx, attendu):
    r = app["moteur"].analyser(question, app["DF"], app["PERIODES"], app["PERIODES_HIST"], contexte(app, ctx))
    assert r.type == attendu["type"]
    rep = r.repartition[1] if r.repartition else None
    if r.type == "calcul":
        assert (r.mesure.cle, r.filtres, rep, r.periode) == (attendu["m"], attendu["f"], attendu["r"], attendu["p"])
    elif r.type == "part":
        assert (r.numerateur, r.filtres, rep) == (attendu["f"], attendu["base"], attendu.get("r"))
    elif r.type == "definition":
        assert r.mesure.cle == attendu["m"]


def reponse(app, question, ctx=None, precedente=None):
    x = app["repondre"](question, contexte(app, ctx), precedente)
    return x, x["texte"]


def test_calculs(app):
    role("drh")
    d, pct, fcfa = app["DF"], app["pct"], app["fcfa"]
    s2, s1 = d[d["periode"] == "2024 S2"], d[d["periode"] == "2024 S1"]
    bk = s2[(s2["genre"] == "F") & (s2["ville_affectation"] == "Bouaké")]
    connus = s2[s2["genre"].isin(["F", "M"])]
    parts = connus.groupby("grade")["genre"].apply(lambda g: (g == "F").mean())
    cdd = s1[s1["contrat"] == "CDD"]
    for question, valeur in [
        ("salaire moyen des femmes à Bouaké", fcfa(bk["salaire_mensuel"].mean())),
        ("part des femmes par grade", pct(parts.max())),
        ("part des femmes par grade", pct(parts.min())),
        ("taux de départ des CDD", pct(cdd["target"].mean())),
        ("combien de personnes de moins de 30 ans", str((s2["age"] < 30).sum())),
        ("combien d'arrivées en 2023", str(d[d["periode"].isin(["2023 S1", "2023 S2"])]["arrivee"].sum())),
    ]:
        assert f"**{valeur}" in reponse(app, question)[1], question


def test_questions_de_suite(app):
    role("drh")
    x, _ = reponse(app, "Taux de départ des CDD ?")
    x, _ = reponse(app, "et par grade ?", None, x["requete"])
    assert x["requete"].filtres == {"contrat": "CDD"} and x["requete"].repartition[1] == "grade"
    x, _ = reponse(app, "et pour les femmes ?", None, x["requete"])
    assert x["requete"].filtres == {"contrat": "CDD", "genre": "F"} and x["requete"].repartition[1] == "grade"


def test_confidentialite_direction(app):
    role("direction")
    ident = app["scores"]()["id"].iloc[0]
    assert "réservées au profil DRH" in reponse(app, f"salaire de {ident}")[1]
    s2 = app["DF"][app["DF"]["periode"] == "2024 S2"]
    g = s2.groupby(["poste", "ville_affectation"]).size()
    poste, ville = g[g < 5].index[0]
    texte = reponse(app, f"salaire moyen des {poste} à {ville}")[1]
    assert "Moins de 5 collaborateurs" in texte and "FCFA" not in texte
    for question, _ in app["QUESTIONS"]:
        assert not re.search(r"OBS\d{6}", reponse(app, question)[1]), question


def test_toutes_les_pages_ont_un_resume(app):
    for nom in ("drh", "direction"):
        role(nom)
        for url, (_, _, questions) in app["PAGES_ASSISTANT"].items():
            ctx = {"page": url, "periode": "2024 S2", "dep": "Tous", "individu": app["scores"]()["id"].iloc[0]}
            for q in ["Résume cette page"] + questions:
                x, texte = reponse(app, q, ctx)
                assert texte and x["requete"].type != "inconnu", (url, q)


def test_couche_semantique(app):
    """Une formulation inconnue des règles : réponse annoncée (« J'ai compris ») si le modèle est sûr, sinon des choix."""
    role("drh")
    assert app["nlp_assistant"].Encodeur()(["salaire"]).shape == (1, 384)
    sur, doute = 0, 0
    for q, intention, _ in __import__("questions_nlp").QUESTIONS:
        x, texte = reponse(app, q)
        if "J'ai compris" in texte:
            sur += 1
            assert "Vouliez-vous dire" not in texte
        elif "Vouliez-vous dire" in texte:
            doute += 1
            assert x["fig"] is None and "Calculé sur" not in texte and x["choix"]
    assert sur >= 10 and doute >= 10
    y = app["repondre"]("ça se barre au DEP04 ?", {}, None, "taux_depart")
    assert y["requete"].mesure.cle == "taux_depart" and y["requete"].filtres == {"departement": "DEP04"}


def test_secours_sans_modele(app, monkeypatch):
    """Sans le modèle, l'assistant continue avec les n-grammes et ne répond jamais directement."""
    nlp = app["nlp_assistant"]
    monkeypatch.setattr(nlp, "Encodeur", lambda: 1 / 0)
    lectures, confiance = nlp.entrainer()("les gens claquent la porte")
    assert "taux_depart" in lectures and confiance == 0.0


@pytest.mark.parametrize("question", ["combien de clients avons-nous à Bouaké", "combien de formations ?", "quelle est la météo ?"])
def test_hors_sujet_sans_chiffre(app, question):
    role("drh")
    x, texte = reponse(app, question)
    assert x["requete"].type == "inconnu" and x["fig"] is None and "Calculé sur" not in texte


def test_banque_et_test_separes():
    """Aucune question du jeu de test ne doit servir à l'apprentissage."""
    from phrases_assistant import PHRASES
    from questions_nlp import QUESTIONS
    from assistant import normaliser
    apprises = {normaliser(p) for v in PHRASES.values() for p in v}
    assert not [q for q, _, _ in QUESTIONS if normaliser(q) in apprises]


def test_dependances_identiques():
    """Streamlit Cloud lit dashboard/requirements.txt : il doit contenir tout ce que liste celui de la racine."""
    lire = lambda f: {x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")}  # noqa: E731
    assert lire(RACINE / "requirements.txt") <= lire(RACINE / "dashboard" / "requirements.txt")


def test_script_accepte_par_streamlit():
    """st.html supprime tout script qui contient une balise : les animations s'arrêteraient sans message."""
    texte = (RACINE / "dashboard" / "animations.html").read_text(encoding="utf-8")
    corps = texte.strip().removeprefix("<script>").removesuffix("</script>")
    assert not re.search(r"</?[a-zA-Z!]", corps)


@pytest.mark.parametrize("question,cle,dep,periode", [
    ("exporte un rapport", "pdf", None, None),
    ("peux-tu me faire un rapport du DEP04 ?", "pdf", "DEP04", None),
    ("tu peux faire un bilan pour 2023 S1", "bilan", None, "2023 S1"),
    ("je veux le raport en pdf", "pdf", None, None),
    ("donne moi le classeur excel du DEP06", "excel", "DEP06", None),
    ("télécharge les données en excel", "excel", None, None),
])
def test_demandes_export(app, question, cle, dep, periode):
    r = app["moteur"].analyser(question, app["DF"], app["PERIODES"], app["PERIODES_HIST"])
    assert (r.type, r.cle, r.filtres.get("departement"), r.periode) == ("export", cle, dep, periode)


def test_par_rapport_a_n_est_pas_un_rapport(app):
    r = app["moteur"].analyser("salaire du DEP04 par rapport à l'entreprise", app["DF"], app["PERIODES"], app["PERIODES_HIST"])
    assert r.type == "calcul" and r.mesure.cle == "salaire"


@pytest.mark.parametrize("question", ["stat", "stats", "donne moi des stats", "je veux des statistiques", "les stats du DEP04", "kpi"])
def test_stat_donne_l_essentiel(app, question):
    role("drh")
    x, texte = reponse(app, question, {"page": "salaires", "periode": "2024 S2", "dep": "Tous"})
    assert x["requete"].type == "resume" and "L'essentiel" in texte and "FCFA" in texte
    assert ("DEP04" in texte.split("L'essentiel")[1].split("\n")[0]) == ("DEP04" in question)


def test_export_de_la_reponse(app):
    import io
    from openpyxl import load_workbook
    role("direction")
    x, _ = reponse(app, "taux de départ par grade")
    y, _ = reponse(app, "exporte ça en excel", None, x["requete"])
    ws = load_workbook(io.BytesIO(y["fichiers"][0][1])).active
    s1 = app["DF"][app["DF"]["periode"] == "2024 S1"]
    attendu = s1.groupby("grade")["target"].mean()
    lu = {ws.cell(i, 1).value: ws.cell(i, 2).value for i in range(5, ws.max_row + 1)}
    assert set(lu) == set(attendu.index) and all(abs(lu[g] - attendu[g]) < 1e-9 for g in lu)


def test_exports_direction_sans_donnee_individuelle(app):
    import io
    from openpyxl import load_workbook
    role("direction")
    x, _ = reponse(app, "classeur excel du DEP04")
    wb = load_workbook(io.BytesIO(x["fichiers"][0][1]), read_only=True)
    contenu = " ".join(str(c) for ws in wb for ligne in ws.iter_rows(values_only=True) for c in ligne if c is not None)
    assert not re.search(r"OBS\d{6}", contenu)
    x, _ = reponse(app, "rapport du DEP04")
    assert x["fichiers"][0][1][:5] == b"%PDF-" and "DEP04" in x["fichiers"][0][2]


@pytest.mark.parametrize("question", ["rapport du DEP01", "rapport du DEP06", "rapport du DEP05 pour 2022 S1"])
def test_rapport_petit_departement(app, question):
    """Aucun groupe assez grand pour certains graphiques : le rapport doit sortir quand même."""
    role("drh")
    assert reponse(app, question)[0]["fichiers"][0][1][:5] == b"%PDF-"


def test_petits_groupes_masques_dans_les_exports(app):
    """DEP01 : certains grades n'ont qu'une personne ; son salaire ne doit pas sortir dans les fichiers de la Direction."""
    import io
    from openpyxl import load_workbook
    s2 = app["DF"][(app["DF"]["periode"] == "2024 S2") & (app["DF"]["departement"] == "DEP01")]
    tailles = s2.groupby("grade").size()
    role("direction")
    x, _ = reponse(app, "classeur excel du DEP01")
    ws = load_workbook(io.BytesIO(x["fichiers"][0][1]))["Rémunération par grade"]
    lignes = {l[0]: l[1:] for l in ws.iter_rows(min_row=5, values_only=True) if l[0]}
    for grade, n in tailles.items():
        assert lignes[grade][0] == n and (lignes[grade][1] is None) == (n < 5), grade
    role("drh")
    x, _ = reponse(app, "classeur excel du DEP01")
    ws = load_workbook(io.BytesIO(x["fichiers"][0][1]))["Rémunération par grade"]
    assert all(l[2] for l in ws.iter_rows(min_row=5, values_only=True) if l[0])


@pytest.mark.parametrize("question,cle,sujet", [
    ("exporte cette page", "pdf", ""),
    ("rapport sur l'absentéisme du DEP04", "pdf", "absenteisme"),
    ("fais-moi un rapport sur les salaires", "pdf", "salaires"),
    ("exporte un rapport sur l'équité salariale", "pdf", "equite-salariale"),
    ("rapport sur les départs des CDD", "pdf", "analyse-departs"),
    ("rapport sur le risque de départ", "pdf", "anticipation"),
    ("rapport sur la diversité", "pdf", "diversite"),
    ("rapport complet du DEP04", "bilan", ""),
    ("exporte le bilan global", "bilan", ""),
])
def test_sujet_du_rapport(app, question, cle, sujet):
    r = app["moteur"].analyser(question, app["DF"], app["PERIODES"], app["PERIODES_HIST"])
    assert (r.type, r.cle, r.sujet) == ("export", cle, sujet)


def test_exporte_cette_page_apres_une_reponse(app):
    """Après une réponse chiffrée, « exporte cette page » vise la page et non le tableau de la réponse."""
    role("drh")
    ctx = {"page": "absenteisme", "periode": "2024 S2", "dep": "Tous"}
    x, _ = reponse(app, "absentéisme par grade", ctx)
    y, _ = reponse(app, "exporte cette page", ctx, x["requete"])
    assert "absenteisme" in y["fichiers"][0][2] and y["fichiers"][0][2].endswith(".pdf")


def test_rapport_de_chaque_page(app):
    """Un rapport par page, sur l'entreprise, un petit département et un filtre par clic."""
    role("direction")
    import rapport_page
    for page in rapport_page.SUJETS:
        for dep, filtre in [("Tous", None), ("DEP01", None), ("DEP04", ("genre", "F"))]:
            per = "2024 S1" if page in ("analyse-departs", "caracteristiques-departs") else "2024 S2"
            x, _ = reponse(app, "exporte cette page", {"page": page, "periode": per, "dep": dep, "filtre": filtre})
            assert x["fichiers"][0][1][:5] == b"%PDF-", (page, dep, filtre)
            assert (dep == "Tous") or dep.lower() in x["fichiers"][0][2]


def test_rapport_refuse_pour_un_groupe_trop_petit(app):
    role("direction")
    s2 = app["DF"][(app["DF"]["periode"] == "2024 S2") & (app["DF"]["departement"] == "DEP01")]
    grade = s2["grade"].value_counts().loc[lambda s: s < 5].index[0]
    x, texte = reponse(app, "exporte cette page", {"page": "salaires", "periode": "2024 S2", "dep": "DEP01", "filtre": ("grade", grade)})
    assert not x["fichiers"] and "moins de 5" in texte


def test_rapport_petits_groupes_masques(app):
    """Le salaire d'un grade de moins de 5 personnes ne sort jamais du rapport."""
    import rapport_page
    df = app["DF"]
    act, _ = app["modele_risque"]()
    don = rapport_page.Donnees(df, act, {"departement": "DEP01"}, "2024 S2", app["PERIODES"], app["PERIODES_HIST"])
    s = don.serie(app["moteur"].PAR_CLE["salaire"], "grade", {})
    tailles = don.tranche(app["moteur"].PAR_CLE["salaire"]).groupby("grade").size()
    assert len(tailles) > len(s) and set(s.index) == set(tailles[tailles >= 5].index)


def test_valeur_inconnue_n_est_pas_zero():
    """Un écart non calculable (moins de 5 femmes) s'affiche « — » et surtout pas « 0,0 % »."""
    import rapport_page
    f = rapport_page.FORMATS["pct"]
    assert (f(float("nan")), f(None), f(-0.0001), f(-0.03)) == ("—", "—", "0,0 %", "-3,0 %")

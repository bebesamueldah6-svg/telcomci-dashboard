"""Chargement, nettoyage et modèle de risque pour le dashboard RH TelcomCI.

Reprend le nettoyage, les 71 variables (dont 15 variables relatives aux pairs)
et le stacker temporel (Logit + LightGBM monotone + ExtraTrees) du notebook
telcopeople_notebook_complet.ipynb.
"""
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

DATA = Path(__file__).resolve().parent.parent / "data" / "raw"

J = [f"jours_abs_m{i}" for i in range(1, 7)]
N = [f"nb_abs_m{i}" for i in range(1, 7)]
A = [f"abs_non_just_m{i}" for i in range(1, 7)]
JOURS_OUVRES_6M = 130          # environ 21,7 jours ouvrés par mois
TAUX_SIGNALEMENT = 0.135       # taux retenu par le stacker (203 personnes)

DATES = ["date_reference", "date_naissance", "date_embauche",
         "date_derniere_promotion", "date_derniere_absence"]

MONO_VARS = [
    "engagement_actuel", "engagement_precedent", "eng_min", "engagement_moyen",
    "ratio_clip", "ratio_salaire_reference", "sal_pct_grade",
]

BUSINESS = [
    "engagement_actuel", "engagement_precedent", "eng_min", "performance_actuelle",
    "ecart_perf_engagement", "ratio_clip", "sal_pct_grade", "anciennete",
    "annees_depuis_promotion", "jours_abs_6m", "abs_non_just_6m", "nj_ratio",
]


def nettoyer(df):
    df = df.copy()
    for c in DATES:
        df[c] = pd.to_datetime(df[c], format="mixed", dayfirst=True, errors="coerce")
    df["salaire_mensuel"] = pd.to_numeric(
        df["salaire_mensuel"].astype(str).str.replace("FCFA", "", regex=False).str.replace(" ", "", regex=False),
        errors="coerce")
    df["ville_affectation"] = df["ville_affectation"].fillna("INCONNU").str.strip().str.title()
    df["departement"] = df["departement"].fillna("INCONNU").str.strip().str.upper().str.replace("DEPT", "DEP", regex=False)
    df["contrat"] = df["contrat"].fillna("INCONNU").str.strip().str.upper().str.replace(".", "", regex=False)
    df["niveau_etude"] = (df["niveau_etude"].fillna("INCONNU").str.strip().str.upper()
                          .str.replace(" ", "", regex=False).str.replace("BAC2", "BAC+2", regex=False)
                          .replace({"BAC+2": "Bac+2", "BAC+3": "Bac+3", "BAC+5": "Bac+5", "DOCTORAT": "Doctorat"}))
    for c in ["genre", "grade", "code_site", "source_sirh"]:
        df[c] = df[c].fillna("INCONNU").astype(str).str.strip().str.upper()
    df["poste"] = df["poste"].fillna("INCONNU").astype(str).str.strip()     # intitulés déjà corrects : conservés

    df.loc[df["salaire_mensuel"] <= 0, "salaire_mensuel"] = np.nan
    ratio = df["salaire_mensuel"] / df["reference_salaire_grade"]
    df.loc[ratio > 4, "salaire_mensuel"] = df.loc[ratio > 4, "salaire_mensuel"] / 10
    for c in ["performance_actuelle", "performance_precedente", "engagement_actuel", "engagement_precedent"]:
        df.loc[(df[c] < 1) | (df[c] > 5), c] = np.nan
    df.loc[df["date_embauche"] > df["date_reference"], "date_embauche"] = pd.NaT
    df.loc[df["date_derniere_absence"] > df["date_reference"], "date_derniere_absence"] = pd.NaT
    df["jours_abs_m1"] = df["jours_abs_m1"].clip(upper=8)
    return df


def creer_variables(df):
    df = df.copy()
    ref = df["date_reference"]
    df["age"] = (ref - df["date_naissance"]).dt.days / 365.25
    df["anciennete"] = (ref - df["date_embauche"]).dt.days / 365.25
    df["age_embauche"] = df["age"] - df["anciennete"]
    df["annees_depuis_promotion"] = (ref - df["date_derniere_promotion"]).dt.days / 365.25
    df["jamais_promu"] = df["date_derniere_promotion"].isna().astype(int)
    df["ratio_salaire_reference"] = df["salaire_mensuel"] / df["reference_salaire_grade"]
    df["taux_evolution_salaire"] = df["salaire_mensuel"] / df["salaire_12m_avant"] - 1
    df["engagement_moyen"] = df[["engagement_actuel", "engagement_precedent"]].mean(axis=1)
    df["performance_moyenne"] = df[["performance_actuelle", "performance_precedente"]].mean(axis=1)
    df["evolution_engagement"] = df["engagement_actuel"] - df["engagement_precedent"]
    df["evolution_performance"] = df["performance_actuelle"] - df["performance_precedente"]
    df["ecart_perf_engagement"] = df["performance_actuelle"] - df["engagement_actuel"]
    df["engagement_manquant"] = df["engagement_actuel"].isna().astype(int)
    df["performance_manquante"] = df["performance_actuelle"].isna().astype(int)
    df["jours_abs_6m"] = df[J].sum(axis=1)
    df["nb_abs_6m"] = df[N].sum(axis=1)
    df["abs_non_just_6m"] = df[A].sum(axis=1)
    df["jours_abs_3m"] = df[J[:3]].sum(axis=1)
    df["tendance_absence"] = df["jours_abs_3m"] - df[J[3:]].sum(axis=1)
    df["mois_avec_absence"] = (df[J] > 0).sum(axis=1)
    presence = df[J].values > 0
    df["mois_depuis_derniere_abs"] = np.where(presence.any(axis=1), presence.argmax(axis=1), 6)

    # 15 variables relatives aux pairs et interactions métier
    d = ["departement", "date_reference"]
    df["ratio_clip"] = df["ratio_salaire_reference"].clip(0.5, 1.6)
    df["eng_min"] = df[["engagement_actuel", "engagement_precedent"]].min(axis=1)
    df["eng_x_ratio"] = df["engagement_actuel"] * df["ratio_clip"]
    df["anciennete_lt6m"] = (df["anciennete"] < 0.5).astype(int)
    df["sal_pct_grade"] = df.groupby(["grade", "date_reference"])["salaire_mensuel"].rank(pct=True)
    df["sal_vs_poste_med"] = df["salaire_mensuel"] / df.groupby("poste")["salaire_mensuel"].transform("median")
    df["ratio_pct_dept"] = df.groupby(d)["ratio_clip"].rank(pct=True)
    for col, prefix in [("engagement_actuel", "eng"), ("performance_actuelle", "perf")]:
        for grp, grp_name in [("departement", "dept"), ("poste", "poste")]:
            gb = df.groupby([grp, "date_reference"])[col]
            df[f"{prefix}_z_{grp_name}"] = (df[col] - gb.transform("mean")) / gb.transform("std")
    df["dept_eng_mean"] = df.groupby(d)["engagement_actuel"].transform("mean")
    df["dept_ratio_mean"] = df.groupby(d)["ratio_clip"].transform("mean")
    df["nj_ratio"] = df["abs_non_just_6m"] / (df["jours_abs_6m"] + 1)
    df["abs_3m_nj"] = df[A[:3]].sum(axis=1)
    return df


A_RETIRER = ["target", "id", "jeu"] + DATES


def charger():
    """Renvoie (données nettoyées train + test empilées, liste des variables du modèle)."""
    train = pd.read_csv(DATA / "telcopeople_train.csv").assign(jeu="historique")
    test = pd.read_csv(DATA / "telcopeople_test.csv").assign(jeu="actuel")
    df = creer_variables(nettoyer(pd.concat([train, test], ignore_index=True)))
    df["taux_absenteisme"] = df["jours_abs_6m"] / JOURS_OUVRES_6M
    df["tranche_age"] = pd.cut(df["age"], [0, 25, 30, 35, 40, 45, 50, 70],
                               labels=["<25", "25-29", "30-34", "35-39", "40-44", "45-49", "50+"], right=False)
    df["tranche_anciennete"] = pd.cut(df["anciennete"], [0, 1, 2, 3, 5, 20],
                                      labels=["<1 an", "1-2 ans", "2-3 ans", "3-5 ans", "5 ans +"], right=False)
    # Affichage : une catégorie manquante s'appelle « Non renseigné » (simple libellé, sans effet sur le modèle)
    for c in ["genre", "departement", "contrat", "niveau_etude", "ville_affectation", "poste", "grade",
              "code_site", "source_sirh"]:
        df[c] = df[c].replace({"INCONNU": "Non renseigné", "Inconnu": "Non renseigné"})
    feats = [c for c in df.columns if c not in A_RETIRER + ["taux_absenteisme", "tranche_age", "tranche_anciennete"]]
    return df, feats


LIBELLES = {
    "ratio_salaire_reference": "Salaire bas par rapport au grade",
    "ratio_clip": "Salaire bas par rapport au grade",
    "sal_pct_grade": "Positionnement salarial dans le grade",
    "sal_vs_poste_med": "Salaire par rapport au poste",
    "ratio_pct_dept": "Salaire relatif dans le département",
    "engagement_moyen": "Engagement faible",
    "engagement_actuel": "Engagement actuel faible",
    "eng_min": "Engagement minimal faible",
    "eng_z_dept": "Engagement relatif au département",
    "eng_z_poste": "Engagement relatif au poste",
    "eng_x_ratio": "Cumul engagement faible et salaire bas",
    "ecart_perf_engagement": "Performant mais désengagé",
    "annees_depuis_promotion": "Longtemps sans promotion",
    "jours_abs_6m": "Absences élevées",
    "abs_non_just_6m": "Absences non justifiées",
    "abs_3m_nj": "Absences récentes non justifiées",
    "nj_ratio": "Part d'absences non justifiées",
    "jours_abs_3m": "Absences récentes",
    "taux_evolution_salaire": "Évolution salariale",
    "contrat": "Type de contrat",
    "code_site": "Site d'affectation",
    "departement": "Département",
    "poste": "Métier",
    "grade": "Grade",
    "genre": "Genre",
    "ville_affectation": "Ville",
    "niveau_etude": "Niveau d'études",
    "source_sirh": "Source SIRH",
    "nb_abs_6m": "Absences fréquentes",
    "mois_avec_absence": "Absences répétées",
    "tendance_absence": "Absences en hausse",
    "mois_depuis_derniere_abs": "Absence récente",
    "evolution_engagement": "Engagement en baisse",
    "performance_actuelle": "Performance",
    "perf_z_dept": "Performance relative au département",
    "perf_z_poste": "Performance relative au poste",
    "jamais_promu": "Jamais promu",
    "anciennete": "Ancienneté",
    "anciennete_lt6m": "Ancienneté inférieure à 6 mois",
    "age": "Âge",
}


def _r01(v):
    return rankdata(v) / len(v)


def _z(v):
    v = np.asarray(v, float)
    med = np.nanmedian(v)
    sd = np.nanstd(v)
    return np.nan_to_num((v - med) / (sd if sd else 1.0), nan=0.0)


def _prep_logit(nums, cats, C=0.003):
    pre = ColumnTransformer([
        ("num", Pipeline([("imputation", SimpleImputer(strategy="median", add_indicator=True)),
                          ("standardisation", StandardScaler())]), nums),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=15), cats),
    ])
    return make_pipeline(pre, LogisticRegression(C=C, max_iter=5000))


def _prep_lgb(feats, seed):
    mono = [(-1 if c in MONO_VARS else 0) for c in feats]
    return lgb.LGBMClassifier(
        n_estimators=300, learning_rate=0.02, num_leaves=5, min_child_samples=50,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.5, reg_lambda=10,
        monotone_constraints=mono, verbose=-1, random_state=seed,
    )


def _prep_extra(nums, cats, seed):
    pre = ColumnTransformer([
        ("n", SimpleImputer(strategy="median", add_indicator=True), nums),
        ("c", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), cats),
    ])
    return make_pipeline(pre, ExtraTreesClassifier(
        n_estimators=400, min_samples_leaf=30, max_features=0.4, n_jobs=-1, random_state=seed,
    ))


def _to_lgb(df, feats, cats):
    d = df[feats].copy()
    for c in cats:
        d[c] = d[c].astype("category")
    return d


def _fit_base(Xa, ya, feats, nums, cats):
    logit = _prep_logit(nums, cats, C=0.003).fit(Xa[feats], ya)
    Xa_lgb = _to_lgb(Xa, feats, cats)
    lgbs = [_prep_lgb(feats, s).fit(Xa_lgb, ya) for s in (42, 43, 44)]
    ets = [_prep_extra(nums, cats, s).fit(Xa[feats], ya) for s in (42, 43, 44)]
    return logit, lgbs, ets


def _predict_base(models, Xb, feats, cats):
    logit, lgbs, ets = models
    pl = logit.predict_proba(Xb[feats])[:, 1]
    Xb_lgb = _to_lgb(Xb, feats, cats)
    lseeds = np.vstack([m.predict_proba(Xb_lgb)[:, 1] for m in lgbs])
    pg = lseeds.mean(axis=0)
    pe = np.mean([m.predict_proba(Xb[feats])[:, 1] for m in ets], axis=0)
    rl, rg, re_ = _r01(pl), _r01(pg), _r01(pe)
    disp = np.vstack([_r01(p) for p in lseeds]).std(axis=0)
    disagreement = np.abs(rl - rg)
    v5 = 0.40 * rl + 0.60 * rg - 0.04 * disagreement
    ecart = pd.to_numeric(Xb["ecart_perf_engagement"], errors="coerce") if "ecart_perf_engagement" in Xb else 0.0
    combo = v5 + 0.0075 * _z(disp) + 0.0025 * _z(ecart)
    return pl, pg, pe, rl, rg, re_, disp, disagreement, combo


def _make_meta(B, preds):
    pl, pg, pe, rl, rg, re_, disp, dis, combo = preds
    M = pd.DataFrame({
        "p_logit": pl, "p_lgb": pg, "p_et": pe,
        "r_logit": rl, "r_lgb": rg, "r_et": re_,
        "r_min": np.minimum(np.minimum(rl, rg), re_),
        "r_median": np.median(np.vstack([rl, rg, re_]), axis=0),
        "r_mean": np.mean(np.vstack([rl, rg, re_]), axis=0),
        "vote12": (np.vstack([rl, rg, re_]) >= 0.88).mean(axis=0),
        "vote15": (np.vstack([rl, rg, re_]) >= 0.85).mean(axis=0),
        "vote19": (np.vstack([rl, rg, re_]) >= 0.81).mean(axis=0),
        "disagreement": dis, "lgb_dispersion": disp, "combo": combo,
    })
    for c in BUSINESS:
        if c in B:
            M[c] = pd.to_numeric(B[c], errors="coerce").reset_index(drop=True)
    return M


class StackerModele:
    """Stacker temporel (Logit C=0.003 + LightGBM monotone + ExtraTrees) compatible scikit-learn."""

    def __init__(self, feats, cats, nums):
        self.feats = feats
        self.cats = cats
        self.nums = nums
        self.base_models = None
        self.logit_modele = None
        self.stacker = None
        self.meta_cols = None

    def fit(self, hist):
        hist = hist.reset_index(drop=True)
        y = hist["target"].astype(int).values
        dates = sorted(hist["date_reference"].unique())

        metas = []
        for d in dates[1:]:
            mt = (hist["date_reference"] < d).values
            mv = (hist["date_reference"] == d).values
            B = hist.loc[mv].reset_index(drop=True)
            bm = _fit_base(hist.loc[mt], y[mt], self.feats, self.nums, self.cats)
            M = _make_meta(B, _predict_base(bm, hist.loc[mv], self.feats, self.cats))
            M["y"] = y[mv]
            metas.append(M)

        self.base_models = _fit_base(hist, y, self.feats, self.nums, self.cats)
        self.logit_modele = self.base_models[0]

        if metas:
            train_meta = pd.concat(metas, ignore_index=True)
            self.meta_cols = [c for c in train_meta.columns if c != "y"]
            self.stacker = make_pipeline(
                SimpleImputer(strategy="median", add_indicator=True),
                StandardScaler(),
                LogisticRegression(C=0.003, max_iter=5000, random_state=42),
            )
            self.stacker.fit(train_meta[self.meta_cols], train_meta["y"])
        return self

    def predict_proba(self, X):
        X = X.reset_index(drop=True)
        if self.stacker is None:
            return self.logit_modele.predict_proba(X[self.feats])
        preds = _predict_base(self.base_models, X, self.feats, self.cats)
        M = _make_meta(X, preds)
        return self.stacker.predict_proba(M[self.meta_cols])


def entrainer_modele(df, feats):
    """Entraîne le stacker temporel sur l'historique."""
    hist = df[df["jeu"] == "historique"]
    cats = [c for c in feats if not pd.api.types.is_numeric_dtype(df[c])]
    nums = [c for c in feats if c not in cats]
    return StackerModele(feats, cats, nums).fit(hist)


def facteurs_individuels(modele, X, n=3):
    """Pour chaque salarié, les n facteurs RH explicites qui augmentent le plus son risque.

    Contributions au log-odds de la logistique, regroupées par libellé métier. Seules les variables
    présentes dans LIBELLES sont affichées ; le score, lui, utilise toutes les variables.
    """
    m = getattr(modele, "logit_modele", modele)
    pre, lr = m[0], m[-1]
    Z = pre.transform(X)
    Z = Z.toarray() if hasattr(Z, "toarray") else Z
    contrib = Z * lr.coef_[0]
    noms = pre.get_feature_names_out()
    racines = []
    for nom in noms:
        nom = nom.split("__", 1)[1]
        if nom.startswith("missingindicator_"):
            racines.append(None)        # donnée manquante : pas un facteur RH à présenter
            continue
        if nom.startswith(("jours_abs_m", "nb_abs_m")):
            nom = "jours_abs_3m"
        elif nom.startswith("abs_non_just_m"):
            nom = "abs_non_just_6m"
        base = next((v for v in ["departement", "code_site", "contrat", "poste", "grade", "genre",
                                 "ville_affectation", "niveau_etude", "source_sirh"] if nom.startswith(v + "_")), nom)
        racines.append(LIBELLES.get(base))   # variables techniques (taille du département, etc.) : non affichées
    garder = [i for i, r in enumerate(racines) if r is not None]
    contrib_df = (pd.DataFrame(contrib[:, garder], columns=[racines[i] for i in garder])
                  .T.groupby(level=0).sum().T)
    resultat = []
    for _, ligne in contrib_df.iterrows():
        top = ligne[ligne > 0].sort_values(ascending=False).head(n)
        resultat.append(" · ".join(top.index))
    return resultat

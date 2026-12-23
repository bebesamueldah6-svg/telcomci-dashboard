"""Accès par choix de profil, sans mot de passe : un clic suffit pour entrer comme DRH ou Direction générale.

Le profil choisi détermine les pages et les données visibles (voir ROLES). Ce n'est pas une protection :
toute personne disposant du lien peut choisir le profil DRH et voir les données individuelles.
"""
import time

import streamlit as st

ROLES = {
    "drh": {"libelle": "DRH", "nom": "Direction des Ressources Humaines", "nominatif": True,
            "icone": ":material/badge:", "bouton": "Entrer en tant que DRH",
            "description": "Accès complet, y compris aux données individuelles (fiche collaborateur, listes nominatives)."},
    "direction": {"libelle": "Direction générale", "nom": "Direction générale", "nominatif": False,
                  "icone": ":material/apartment:", "bouton": "Entrer en tant que Direction",
                  "description": "Indicateurs agrégés uniquement : aucune donnée individuelle."},
}
DUREE_SESSION = 2 * 3600          # secondes


def connecter(role):
    st.session_state["utilisateur"] = {"identifiant": role, "role": role, "nom": ROLES[role]["nom"],
                                       "depuis": time.time()}


def utilisateur():
    """Utilisateur connecté (ou None si absent ou session expirée)."""
    u = st.session_state.get("utilisateur")
    if u and time.time() - u["depuis"] > DUREE_SESSION:
        st.session_state.pop("utilisateur", None)
        st.session_state["session_expiree"] = True
        return None
    return u


def peut_voir_nominatif():
    u = utilisateur()
    return bool(u and ROLES[u["role"]]["nominatif"])


def deconnecter():
    for cle in list(st.session_state.keys()):
        del st.session_state[cle]


CSS_CONNEXION = """<style>
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 1.5rem !important; padding-bottom: 0 !important; max-width: 1300px;}
.cx-panneau {background: #000; border-radius: 18px; padding: 48px 46px; min-height: 86vh; color: #fff;
  display: flex; flex-direction: column; justify-content: space-between; position: relative; overflow: hidden;}
.cx-panneau:after {content: ""; position: absolute; right: -120px; bottom: -120px; width: 380px; height: 380px;
  border-radius: 50%; border: 46px solid #FF7900; opacity: .9; z-index: 0;}
.cx-marque {font-size: 1.35rem; font-weight: 700; letter-spacing: -.01em;}
.cx-marque b {color: #FF7900;}
.cx-contenu {position: relative; z-index: 1;}
.cx-pastille {display: inline-block; color: #FF7900; border: 1px solid #FF7900; padding: 4px 12px;
  border-radius: 999px; font-size: .78rem; font-weight: 600; margin-bottom: 18px;}
.cx-accroche {font-size: 2.5rem; line-height: 1.15; font-weight: 800; letter-spacing: -.02em; margin: 0 0 14px;}
.cx-accroche span {color: #FF7900;}
.cx-sous {color: #CCC; font-size: 1rem; max-width: 460px; line-height: 1.55;}
.cx-chiffres {display: flex; gap: 40px; margin-top: 34px;}
.cx-v {display: inline-block; font-size: 1.75rem; font-weight: 800; line-height: 1.1; padding-bottom: 8px;
  background: linear-gradient(#FF7900, #FF7900) bottom left / 34px 3px no-repeat;}
.cx-l {font-size: .8rem; color: #AAA; margin-top: 8px;}
.cx-pied {color: #999; font-size: .78rem; position: relative; z-index: 1; background: #000;
  padding: 4px 8px 4px 0; width: fit-content;}
.cx-titre {font-size: 2rem; font-weight: 800; color: #000; letter-spacing: -.02em;}
.cx-st {color: #6B6B6B; font-size: .95rem; margin: .3rem 0 1.4rem;}
.cx-profil {font-size: 1.15rem; font-weight: 800; color: #000;}
.cx-desc {color: #555; font-size: .88rem; line-height: 1.5; margin: .2rem 0 .3rem;}
.cx-legal {color: #999; font-size: .78rem; text-align: center; margin-top: 1.6rem;}
button[data-testid^="stBaseButton-primary"], button[data-testid^="stBaseButton-primary"] p {
  background: #FF7900 !important; border-color: #FF7900 !important; color: #000 !important; font-weight: 700;}
button[data-testid^="stBaseButton-primary"]:hover, button[data-testid^="stBaseButton-primary"]:hover p {
  background: #000 !important; border-color: #000 !important; color: #fff !important;}
@media (max-width: 760px) {.cx-panneau {display: none;}}
</style>"""


def page_connexion(nb_analyses):
    st.markdown(CSS_CONNEXION, unsafe_allow_html=True)
    gauche, _, droite = st.columns([1.15, .12, .85], vertical_alignment="center")
    with gauche:
        st.markdown(f"""<div class='cx-panneau'>
<div class='cx-marque'><b>TelcomCI</b> HR Analytics</div>
<div class='cx-contenu'><div class='cx-pastille'>Direction des Ressources Humaines</div>
<div class='cx-accroche'>Pilotez vos effectifs.<br><span>Anticipez les départs.</span></div>
<div class='cx-sous'>Effectifs, masse salariale, absentéisme, performance et turnover réunis dans un seul tableau de bord, mis à jour chaque semestre.</div>
<div class='cx-chiffres'><div><div class='cx-v'>1 507</div><div class='cx-l'>collaborateurs</div></div>
<div><div class='cx-v'>10</div><div class='cx-l'>départements</div></div>
<div><div class='cx-v'>{nb_analyses}</div><div class='cx-l'>analyses</div></div></div></div>
<div class='cx-pied'>Données au 31/12/2024 · Projet MDSBDIA · INP-HB Yamoussoukro</div></div>""", unsafe_allow_html=True)
    with droite:
        st.markdown("<div class='cx-titre'>Connexion</div><div class='cx-st'>Choisissez votre profil pour accéder au tableau de bord</div>",
                    unsafe_allow_html=True)
        if st.session_state.pop("session_expiree", False):
            st.info("Votre session a expiré. Choisissez à nouveau votre profil.")
        for role, r in ROLES.items():
            with st.container(border=True, key=f"cx_profil_{role}"):
                st.markdown(f"<div class='cx-profil'>{r['libelle']}</div><div class='cx-desc'>{r['description']}</div>",
                            unsafe_allow_html=True)
                st.button(r["bouton"], key=f"entrer_{role}", type="primary", icon=r["icone"], width="stretch",
                          on_click=connecter, args=(role,))
        st.markdown(f"<div class='cx-legal'>Session de {DUREE_SESSION // 3600} h</div>", unsafe_allow_html=True)

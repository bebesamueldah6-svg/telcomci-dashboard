# Dashboard RH TelcomCI

**Version Power BI (publiée) :** [ouvrir le rapport](https://app.powerbi.com/view?r=eyJrIjoiMGEyYzkyNjUtZjg0Yy00YmI5LThiYjktYmY4YjJiNTRjMGIzIiwidCI6IjFiMWY3NzkzLWU3NjUtNDhjYy04NmZmLTYzNGUwN2Q1NjhlNCJ9)

**Version Streamlit** : décrite ci-dessous, déployable sur Streamlit Community Cloud.

Dashboard interactif Streamlit pour la Direction des Ressources Humaines. Il permet de suivre les effectifs, la masse salariale, l'absentéisme, la performance, l'engagement et le turnover, et il identifie les collaborateurs à risque de départ.

## Contenu

Navigation en haut de page par domaine. L'accueil présente toutes les pages autour du cercle « cycle de vie du collaborateur ». Chaque page indique la **population couverte** (effectif, valeurs non renseignées, couverture des évaluations).

| Domaine | Pages |
|---|---|
| Pilotage | Vue d'ensemble RH |
| Effectifs | Analyse démographique · Diversité · Historique et tendances · Nouveaux arrivants · Profil département · Fiche collaborateur (DRH uniquement) |
| Rémunération | Analyse salariale · Équité salariale F / H |
| Absentéisme | Absentéisme · Absences par département |
| Performance | Évaluation de la performance |
| Turnover | Analyse des départs · Caractéristiques des départs observés · Anticipation des départs |
| Données | Qualité des données · Exports |

### Anticipation des départs

- Quatre niveaux relatifs : **Très élevé** (5 % des scores les plus hauts), **Élevé** (5 à 16 %), **Modéré** (16 à 50 %), **Faible** (moitié basse). Jamais de prédiction « partira / ne partira pas ».
- Pour chaque niveau, le **taux de départ réellement observé** en validation temporelle (modèle entraîné sur le passé, appliqué aux 3 dernières cohortes connues) : environ 30 %, 22 %, 12 % et 4 %.
- **Capacité d'accompagnement** : pour N collaborateurs accompagnés, départs historiquement attendus dans le groupe, part des départs couverte, personnes accompagnées qui ne seraient probablement pas parties.
- **Explication individuelle** (fiche collaborateur) : ce qui augmente le score, ce qui le nuance, avec la valeur du collaborateur face à une référence explicite, et ce qu'il faut vérifier humainement.
- Le **genre** et la source SIRH sont exclus du modèle du dashboard (aucune perte de performance : AUC 0,718 contre 0,719).
- Le score ne peut fonder aucune décision défavorable (sanction, rémunération, promotion, formation).

### Assistant RH

- Un bouton **Assistant** apparaît en bas à droite des pages d'analyse. Il ouvre une conversation à droite de l'écran, qui tient compte de la page : mesure principale, période, département et filtre par clic. L'icône ampoule du panneau donne les questions fréquentes et des exemples.
- Il comprend une mesure, des filtres, une comparaison ou une évolution, les questions de suite (« et par grade ? »), les demandes de définition et « Résume cette page ». Les fautes de frappe courantes sont corrigées.
- Chaque réponse indique le périmètre calculé. Un mot important inconnu n'est jamais ignoré : l'assistant dit qu'il n'a pas l'information.
- Compréhension en cascade : les règles d'abord (`assistant.py`) ; si elles échouent, une couche n-grammes de caractères (TF-IDF et régression logistique, `nlp_assistant.py`) propose jusqu'à trois lectures, « Vouliez-vous dire… ? ». Elle ne donne jamais un chiffre sans ce choix : en validation croisée, elle propose la bonne lecture dans 60 % des cas environ.
- Pour l'enrichir : ajouter des formulations dans `phrases_assistant.py`. Pour l'évaluer, et la comparer à un modèle multilingue distillé : `python tests/comparer_approches.py` (mode d'emploi en tête du fichier). Questions d'utilisateurs à saisir dans `tests/questions_externes.csv`.
- Aucune IA externe : les réponses sont calculées par des règles (`assistant.py`), aucune donnée ne quitte l'application.
- Profil Direction : aucune donnée individuelle, et pas de résultat pour un groupe de moins de 5 personnes.
- Tests : `pip install pytest` puis `python -m pytest tests` (questions de référence dans `tests/questions_assistant.py`).

### Définitions

- *Taux d'absentéisme* = jours d'absence sur 6 mois ÷ 130 jours ouvrés.
- *Taux de départ* = part des collaborateurs partis dans les 6 mois suivant la date de référence. Il n'est connu que pour les photographies historiques (juin 2022 à juin 2024).
- *Arrivée* = embauche dans les 6 mois précédant la date de référence.
- Une valeur **non renseignée** n'est jamais comptée comme une valeur faible.

## Connexion et rôles

La page d'entrée propose deux profils : un clic suffit pour entrer, sans mot de passe.

| Profil | Accès |
|---|---|
| **DRH** | Toutes les pages, y compris la fiche collaborateur, la liste nominative d'anticipation et les exports nominatifs |
| **Direction générale** | Indicateurs agrégés uniquement : pas de fiche collaborateur, pas de liste nominative, exports agrégés |

Les restrictions sont appliquées côté serveur : une page réservée n'existe pas dans la navigation du profil Direction, même en tapant son adresse. La session expire après 2 heures.

### Confidentialité

Le choix du profil n'est pas une protection : toute personne disposant du lien peut entrer comme DRH et voir les données individuelles. Pour limiter l'accès, réserver l'application à des personnes invitées (Streamlit Cloud → application → **Settings** → **Sharing**) et garder le dépôt GitHub **privé**, sinon les fichiers CSV restent téléchargeables.

## Fichiers

```
dashboard/
├── app.py             # interface : navigation, pages, rôles
├── preparation.py     # nettoyage, variables et modèle (identiques au notebook de modélisation)
├── anticipation.py    # niveaux de risque, validation temporelle, capacité, explications
├── qualite.py         # audit de qualité des données
├── assistant.py       # moteur de questions de l'Assistant RH (règles, sans IA externe)
├── nlp_assistant.py   # couche n-grammes de l'assistant
├── phrases_assistant.py  # phrases d'apprentissage de cette couche
├── auth.py            # page d'entrée, choix du profil, rôles
├── exports.py         # classeur Excel et synthèse PDF
├── requirements.txt   # dépendances
└── README.md
.streamlit/config.toml # thème
data/raw/              # telcopeople_train.csv, telcopeople_test.csv
```

Le modèle est réentraîné au démarrage (quelques secondes, mis en cache ensuite) : aucun fichier de modèle n'est nécessaire.

## Lancer en local

Depuis la racine du dépôt :

```bash
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py
```

## Déployer sur Streamlit Community Cloud

1. Sur https://share.streamlit.io : **Create app** → dépôt, branche `main`, fichier `dashboard/app.py`.
2. Les mises à jour poussées sur `main` sont redéployées automatiquement.

## Usage des outils d'IA

- **Outils** : Claude (Anthropic), utilisé comme assistant de développement pour le dashboard.
- **Usages principaux** : proposition de mises en page et de styles Streamlit, écriture du code des pages, des exports (Excel, PDF) et du moteur de questions libres, captures d'écran pour relecture.
- **Méthode** : chaque proposition a été faite sur une branche séparée, montrée en captures, puis validée, modifiée ou rejetée par l'équipe avant d'être fusionnée sur `main`.
- **Rejeté ou modifié par l'équipe** : tuiles à bande latérale colorée, premiers avatars dessinés à la main (remplacés par DiceBear Avataaars), fond crème trop pâle, titre renommé (le nom TelcomCI a été conservé).
- **Vérifié** : les chiffres affichés sont recalculés à partir des données (pas saisis à la main) ; le plan d'action repose sur des règles explicites, identiques dans la page Recommandations et dans le bilan PDF.
- **Décisions prises par l'équipe** : charte inspirée d'Orange, séparation des rôles DRH / Direction générale, exclusion du genre des variables du modèle, usage du niveau de risque comme aide à l'entretien et jamais comme critère de décision.

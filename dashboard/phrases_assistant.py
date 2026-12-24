"""Banque de phrases de l'Assistant RH : façons courantes de demander chaque chose, pour la couche statistique.

Une clé = une mesure du moteur, une réponse du catalogue, ou « hors_sujet » (l'assistant doit alors refuser).
Pour l'enrichir : ajouter ici de vraies questions mal comprises. Ne jamais y copier celles du jeu de test
(tests/questions_nlp.py), sinon l'évaluation ne vaut plus rien.
"""
PHRASES = {
    "taux_depart": """les gens s'en vont|qui nous quitte|on perd du monde|ils claquent la porte|le personnel se barre
        les employés fuient l'entreprise|l'hémorragie de personnel|combien nous ont lâchés|les collaborateurs ne restent pas
        le personnel ne reste pas longtemps|taux de sortie|sorties du personnel|abandon de poste|les gens se cassent
        ils vont voir ailleurs|taux de rétention|on garde nos employés|fidélité du personnel|départs volontaires|churn
        les gens plaquent leur travail|ils ont mis les voiles|personnel qui s'en va|quel service se vide""",
    "salaire": """combien ils sont payés|les gens gagnent combien|quel est le revenu|paie mensuelle|fiche de paie moyenne
        combien ça gagne|la rémunération des gens|quels sont les revenus|ils perçoivent combien|traitement mensuel
        combien d'argent reçoivent les employés|niveau de paye|les mieux rémunérés|combien on leur donne par mois|gains mensuels
        appointements|combien ils encaissent|le salaire de base|émoluments""",
    "masse": """dépenses de personnel|charges de personnel|combien l'entreprise dépense pour ses employés|total des paies
        somme de tous les salaires|combien on débourse pour le personnel|facture salariale|enveloppe des salaires
        charge salariale totale|combien coûtent les employés|dépense mensuelle en personnel|frais de personnel""",
    "absenteisme": """les gens manquent le travail|qui ne vient pas travailler|présence au bureau|assiduité du personnel
        les gens sèchent|manque d'assiduité|taux de présence|arrêts de travail|congés maladie|ceux qui ne se présentent pas
        les employés ne sont pas là|personnel manquant|combien sont en arrêt|les gens ne viennent pas bosser
        où manque-t-on de présence|les bureaux sont vides""",
    "abs_non_just": """manquer sans prévenir|ne pas venir sans raison|sans motif valable|sans certificat|ils ne préviennent pas
        manquer le travail sans excuse|sans justificatif|pas venus sans prévenir|absents sans autorisation""",
    "arrivees": """les nouvelles recrues|qui vient d'entrer|on a pris combien de gens|nouveaux venus|ont rejoint l'entreprise
        intégrations récentes|les derniers entrés|personnes qui ont intégré la société|nouveaux employés|on a engagé qui
        combien ont signé chez nous|personnel récemment intégré|les bleus|combien de monde on a fait venir""",
    "performance": """qui travaille bien|les gens sont-ils efficaces|résultats des employés|rendement du personnel|productivité
        qualité du travail|les plus compétents|qui bosse le mieux|efficacité des équipes|appréciation des chefs
        les gens sont bons|niveau des équipes|les meilleurs éléments|qui est le plus productif|ils font du bon boulot""",
    "engagement": """les gens sont-ils contents|ambiance au travail|moral des équipes|bien-être des employés|le moral
        les gens aiment leur travail|sont-ils heureux|investissement personnel|envie de travailler|attachement à l'entreprise
        climat social|les équipes sont démotivées|ils se sentent bien|enthousiasme du personnel""",
    "part_risque": """qui va bientôt nous lâcher|qui pourrait s'en aller|sur le point de démissionner|qui menace de s'en aller
        les gens en danger|collaborateurs à surveiller|qui est sur la sellette|prêts à s'en aller|signaux d'alerte
        personnes instables|qui risque de claquer la porte|futurs partants|personnel à surveiller de près""",
    "effectif": """on est combien de têtes|taille de l'entreprise|combien d'employés|combien de monde|la main d'oeuvre
        nombre de têtes|combien de bras|taille des équipes|on a combien de staff|le personnel compte combien
        volume de personnel|combien de travailleurs|quel service est le plus gros|headcount""",
    "age": """les gens sont vieux|le personnel vieillit|sont-ils jeunes|pyramide des âges|quel est l'âge des gens
        vieillissement du personnel|ils ont quel âge|année de naissance|les plus vieux""",
    "anciennete": """depuis combien de temps ils sont là|ils sont là depuis longtemps|années de maison|durée dans l'entreprise
        depuis quand travaillent-ils ici|les plus anciens|années de service|temps passé dans la boîte|les vieux de la vieille""",
    "ecart_fh": """les hommes sont-ils avantagés|discrimination salariale|les femmes sont lésées|à travail égal salaire égal
        paye-t-on pareil les deux sexes|inégalités de paie|les hommes touchent-ils davantage|parité des salaires""",
    "actions": """on fait quoi maintenant|quelle est la solution|comment garder nos talents|par où commencer
        comment régler le problème|que proposes-tu|quelles décisions prendre|comment stopper l'hémorragie|une idée pour s'améliorer""",
    "profils": """qu'est-ce qui les pousse à s'en aller|quel genre de personne nous quitte|portrait de ceux qui s'en vont
        pourquoi ils nous quittent|c'est quoi le profil type de ceux qui nous lâchent|qu'est-ce qui explique les sorties""",
    "hors_sujet": """quelle est la météo|qui a gagné le match|raconte une blague|écris un poème|le prix de l'action en bourse
        quel est le chiffre d'affaires|combien de clients|les ventes du mois|part de marché|combien de formations
        jours de congés restants|numéro de téléphone du directeur|qui est le patron|mot de passe oublié|traduis cette phrase
        quelle heure est-il|le cours du dollar|la recette du foutou|capitale du Burkina|combien d'abonnés mobiles
        qualité du réseau 4G|bénéfice de l'entreprise|impôts à payer|qui est le président|combien de voitures de fonction
        budget publicité|nombre de boutiques|télétravail autorisé|date du prochain séminaire|adresse du siège
        combien d'enfants ont les employés|situation matrimoniale|religion des employés|nombre d'ordinateurs|horaires d'ouverture
        accidents du travail|heures supplémentaires|primes de fin d'année|syndicat|combien d'antennes relais|pannes réseau
        promotions accordées|mutations internes|nombre de stagiaires|cantine|parking|assurance maladie""",
}
PHRASES = {cle: [p.strip() for ligne in v.split("\n") for p in ligne.split("|") if p.strip()] for cle, v in PHRASES.items()}

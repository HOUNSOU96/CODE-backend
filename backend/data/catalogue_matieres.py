"""
Catalogue central des matières, activités et domaines de CODE.

Les identifiants sont des identifiants techniques stables.
Ne pas les renommer sans prévoir la migration des anciennes données.
"""

from copy import deepcopy


CATALOGUE_MATIERES = [

    # --------------------------------------------------------
    # CATÉGORIES GÉNÉRALES
    # --------------------------------------------------------

    {"id": "sciences", "label": "Sciences", "categorie": "Général",
     "type": "categorie", "parent_id": None},

    {"id": "pct", "label": "Physique-Chimie-Technologie", "categorie": "Sciences",
     "type": "categorie", "parent_id": "sciences",
     "aliases": ["physiquechimie", "physique_chimie"]},

    {"id": "langue", "label": "Langues", "categorie": "Général",
     "type": "categorie", "parent_id": None},

    {"id": "histoire", "label": "Histoire", "categorie": "Sciences humaines",
     "type": "categorie", "parent_id": None},

    {"id": "geographie", "label": "Géographie", "categorie": "Sciences humaines",
     "type": "categorie", "parent_id": None},

    {"id": "informatique", "label": "Informatique", "categorie": "Technologies",
     "type": "categorie", "parent_id": None},

    {"id": "musique", "label": "Musique", "categorie": "Arts",
     "type": "categorie", "parent_id": None},

    {"id": "eps", "label": "Éducation physique et sportive", "categorie": "Sport",
     "type": "categorie", "parent_id": None},

    {"id": "divertissement", "label": "Divertissement", "categorie": "Loisirs",
     "type": "categorie", "parent_id": None},

    {"id": "academique", "label": "Univers académique", "categorie": "Académique",
     "type": "categorie", "parent_id": None},

    # --------------------------------------------------------
    # MATIÈRES ET DISCIPLINES
    # --------------------------------------------------------

    {"id": "maths", "label": "Mathématiques", "categorie": "Sciences",
     "type": "matiere", "parent_id": "sciences",
     "aliases": ["mathematiques", "mathematique", "math"]},

    {"id": "physique", "label": "Physique", "categorie": "PCT",
     "type": "matiere", "parent_id": "pct"},

    {"id": "chimie", "label": "Chimie", "categorie": "PCT",
     "type": "matiere", "parent_id": "pct"},

    {"id": "technologie", "label": "Technologie", "categorie": "PCT",
     "type": "matiere", "parent_id": "pct"},

    {"id": "svt", "label": "Sciences de la Vie et de la Terre",
     "categorie": "Sciences", "type": "matiere", "parent_id": "sciences"},

    {"id": "philosophie", "label": "Philosophie",
     "categorie": "Sciences humaines", "type": "matiere", "parent_id": None},

    {"id": "intelligenceartificielle", "label": "Intelligence artificielle",
     "categorie": "Informatique", "type": "matiere", "parent_id": "informatique",
     "aliases": ["intelligence artificielle"]},

    # Langues
    {"id": "fon", "label": "Fon", "categorie": "Langues",
     "type": "matiere", "parent_id": "langue"},

    {"id": "francais", "label": "Français", "categorie": "Langues",
     "type": "matiere", "parent_id": "langue"},

    {"id": "anglais", "label": "Anglais", "categorie": "Langues",
     "type": "matiere", "parent_id": "langue"},

    {"id": "allemand", "label": "Allemand", "categorie": "Langues",
     "type": "matiere", "parent_id": "langue"},

    {"id": "espagnole", "label": "Espagnol", "categorie": "Langues",
     "type": "matiere", "parent_id": "langue",
     "aliases": ["espagnol"]},

    {"id": "chinois", "label": "Chinois", "categorie": "Langues",
     "type": "matiere", "parent_id": "langue"},

    # Informatique et programmation
    {"id": "htmlcss", "label": "HTML et CSS", "categorie": "Informatique",
     "type": "matiere", "parent_id": "informatique"},

    {"id": "python", "label": "Python", "categorie": "Informatique",
     "type": "matiere", "parent_id": "informatique"},

    {"id": "javascript", "label": "JavaScript", "categorie": "Informatique",
     "type": "matiere", "parent_id": "informatique"},

    {"id": "langager", "label": "Langage R", "categorie": "Informatique",
     "type": "matiere", "parent_id": "informatique"},

    {"id": "langagec", "label": "Langage C", "categorie": "Informatique",
     "type": "matiere", "parent_id": "informatique"},

    {"id": "langagecplusplus", "label": "C++", "categorie": "Informatique",
     "type": "matiere", "parent_id": "informatique"},

    # --------------------------------------------------------
    # HISTOIRE
    # --------------------------------------------------------

    {"id": "histoirebenin", "label": "Histoire du Bénin",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoirefrance", "label": "Histoire de la France",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoireetatsunis", "label": "Histoire des États-Unis",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoirerussie", "label": "Histoire de la Russie",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoirejapon", "label": "Histoire du Japon",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoirechine", "label": "Histoire de la Chine",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoireinde", "label": "Histoire de l'Inde",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoireurss", "label": "Histoire de l'URSS",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoireafrique", "label": "Histoire de l'Afrique",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoireamerique", "label": "Histoire de l'Amérique",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    {"id": "histoireasie", "label": "Histoire de l'Asie",
     "categorie": "Histoire", "type": "matiere", "parent_id": "histoire"},

    # --------------------------------------------------------
    # GÉOGRAPHIE
    # --------------------------------------------------------

    {"id": "geographiebenin", "label": "Géographie du Bénin",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographiefrance", "label": "Géographie de la France",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographieetatsunis", "label": "Géographie des États-Unis",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographierussie", "label": "Géographie de la Russie",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographiejapon", "label": "Géographie du Japon",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographiechine", "label": "Géographie de la Chine",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographieinde", "label": "Géographie de l'Inde",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographieurss", "label": "Géographie de l'URSS",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographieafrique", "label": "Géographie de l'Afrique",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographieamerique", "label": "Géographie de l'Amérique",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    {"id": "geographieasie", "label": "Géographie de l'Asie",
     "categorie": "Géographie", "type": "matiere", "parent_id": "geographie"},

    # --------------------------------------------------------
    # MUSIQUE
    # --------------------------------------------------------

    {"id": "piano", "label": "Piano", "categorie": "Musique",
     "type": "activite", "parent_id": "musique"},

    {"id": "guitare", "label": "Guitare", "categorie": "Musique",
     "type": "activite", "parent_id": "musique"},

    {"id": "batterie", "label": "Batterie", "categorie": "Musique",
     "type": "activite", "parent_id": "musique"},

    {"id": "fanfare", "label": "Fanfare", "categorie": "Musique",
     "type": "activite", "parent_id": "musique"},

    {"id": "trompette", "label": "Trompette", "categorie": "Musique",
     "type": "activite", "parent_id": "musique"},

    {"id": "chant", "label": "Chant", "categorie": "Musique",
     "type": "activite", "parent_id": "musique"},

    # --------------------------------------------------------
    # EPS ET SPORTS
    # --------------------------------------------------------

    {"id": "gymnastique", "label": "Gymnastique", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "enchainement", "label": "Enchaînements", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "grimper", "label": "Grimper", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "sautenlongueur", "label": "Saut en longueur", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "sautenhauteur", "label": "Saut en hauteur", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "triplesaut", "label": "Triple saut", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "football", "label": "Football", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "basketball", "label": "Basketball", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "volleyball", "label": "Volleyball", "categorie": "EPS",
     "type": "activite", "parent_id": "eps",
     "aliases": ["voleyball"]},

    {"id": "course", "label": "Course", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "coursehaies", "label": "Course de haies", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    {"id": "corde", "label": "Saut à la corde", "categorie": "EPS",
     "type": "activite", "parent_id": "eps"},

    # --------------------------------------------------------
    # DIVERTISSEMENT ET AUTRES APPRENTISSAGES
    # --------------------------------------------------------

    {"id": "jeux", "label": "Jeux", "categorie": "Divertissement",
     "type": "activite", "parent_id": "divertissement"},

    {"id": "bricolage", "label": "Bricolage", "categorie": "Divertissement",
     "type": "activite", "parent_id": "divertissement"},

    {"id": "proverbesetvertus", "label": "Proverbes et vertus",
     "categorie": "Divertissement", "type": "activite",
     "parent_id": "divertissement"},

    {"id": "libertefinanciere", "label": "Liberté financière",
     "categorie": "Divertissement", "type": "activite",
     "parent_id": "divertissement"},

    {"id": "trading", "label": "Trading", "categorie": "Divertissement",
     "type": "activite", "parent_id": "divertissement"},

    {"id": "1xbet", "label": "1xBet", "categorie": "Divertissement",
     "type": "activite", "parent_id": "divertissement"},

    # --------------------------------------------------------
    # DOMAINES ACADÉMIQUES
    # --------------------------------------------------------

    {"id": "mathematiques", "label": "Mathématiques",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique", "aliases": ["maths"]},

    {"id": "physique-academique", "label": "Physique",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "chimie-academique", "label": "Chimie",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "sciences-vie", "label": "Sciences de la vie",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "sciences-terre", "label": "Sciences de la Terre",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "informatique-academique", "label": "Informatique",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "langues-academique", "label": "Langues",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "sciences-humaines-sociales", "label": "Sciences humaines et sociales",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    {"id": "litterature-arts", "label": "Littérature et arts",
     "categorie": "Académique", "type": "domaine",
     "parent_id": "academique"},

    # Mathématiques : sous-domaines
    *[
        {"id": ident, "label": label, "categorie": "Mathématiques",
         "type": "sous_domaine", "parent_id": "mathematiques"}
        for ident, label in [
            ("nombres-calculs", "Nombres et calculs"),
            ("algebre", "Algèbre"),
            ("geometrie", "Géométrie"),
            ("analyse", "Analyse"),
            ("probabilites", "Probabilités"),
            ("statistiques", "Statistiques"),
            ("logique-mathematique", "Logique mathématique"),
            ("mathematiques-discretes", "Mathématiques discrètes"),
            ("mathematiques-appliquees", "Mathématiques appliquées"),
        ]
    ],

    # Physique : sous-domaines
    *[
        {"id": ident, "label": label, "categorie": "Physique",
         "type": "sous_domaine", "parent_id": "physique-academique"}
        for ident, label in [
            ("mecanique", "Mécanique"),
            ("electricite-physique", "Électricité"),
            ("optique", "Optique"),
            ("thermodynamique", "Thermodynamique"),
            ("ondes", "Ondes et vibrations"),
            ("electromagnetisme", "Électromagnétisme"),
            ("physique-moderne", "Physique moderne"),
            ("physique-nucleaire", "Physique nucléaire"),
            ("physique-spatiale", "Physique spatiale"),
        ]
    ],

    # Chimie : sous-domaines
    *[
        {"id": ident, "label": label, "categorie": "Chimie",
         "type": "sous_domaine", "parent_id": "chimie-academique"}
        for ident, label in [
            ("chimie-generale", "Chimie générale"),
            ("chimie-organique", "Chimie organique"),
            ("chimie-minerale", "Chimie minérale"),
            ("chimie-analytique", "Chimie analytique"),
            ("biochimie", "Biochimie"),
            ("thermochimie", "Thermochimie"),
        ]
    ],

    # Sciences de la vie
    *[
        {"id": ident, "label": label, "categorie": "Sciences de la vie",
         "type": "sous_domaine", "parent_id": "sciences-vie"}
        for ident, label in [
            ("biologie-cellulaire", "Biologie cellulaire"),
            ("genetique", "Génétique"),
            ("microbiologie", "Microbiologie"),
            ("physiologie", "Physiologie"),
            ("ecologie", "Écologie"),
            ("evolution", "Évolution"),
        ]
    ],

    # Sciences de la Terre
    *[
        {"id": ident, "label": label, "categorie": "Sciences de la Terre",
         "type": "sous_domaine", "parent_id": "sciences-terre"}
        for ident, label in [
            ("geologie", "Géologie"),
            ("geophysique", "Géophysique"),
            ("meteorologie", "Météorologie"),
            ("climatologie", "Climatologie"),
            ("hydrologie", "Hydrologie"),
        ]
    ],

    # Informatique académique
    *[
        {"id": ident, "label": label, "categorie": "Informatique",
         "type": "sous_domaine", "parent_id": "informatique-academique"}
        for ident, label in [
            ("algorithmique", "Algorithmique"),
            ("systemes", "Systèmes informatiques"),
            ("bases-donnees", "Bases de données"),
            ("reseaux-informatiques", "Réseaux informatiques"),
            ("genie-logiciel", "Génie logiciel"),
        ]
    ],

    # Langues académiques
    *[
        {"id": ident, "label": label, "categorie": "Langues",
         "type": "sous_domaine", "parent_id": "langues-academique"}
        for ident, label in [
            ("francais-academique", "Français"),
            ("anglais-academique", "Anglais"),
            ("espagnol-academique", "Espagnol"),
            ("allemand-academique", "Allemand"),
            ("langues-africaines", "Langues africaines"),
            ("linguistique", "Linguistique"),
            ("communication", "Communication"),
            ("traduction", "Traduction"),
        ]
    ],

    # Sciences humaines et sociales
    *[
        {"id": ident, "label": label, "categorie": "Sciences humaines et sociales",
         "type": "sous_domaine", "parent_id": "sciences-humaines-sociales"}
        for ident, label in [
            ("histoire-academique", "Histoire"),
            ("geographie-academique", "Géographie"),
            ("sociologie", "Sociologie"),
            ("psychologie", "Psychologie"),
            ("economie", "Économie"),
            ("philosophie-academique", "Philosophie"),
        ]
    ],

    # Littérature et arts
    *[
        {"id": ident, "label": label, "categorie": "Littérature et arts",
         "type": "sous_domaine", "parent_id": "litterature-arts"}
        for ident, label in [
            ("litterature", "Littérature"),
            ("poesie", "Poésie"),
            ("theatre", "Théâtre"),
            ("histoire-art", "Histoire de l'art"),
            ("cinema", "Cinéma"),
            ("musique-academique", "Musique"),
        ]
    ],
]


# Tous les éléments sont actifs par défaut.
for element in CATALOGUE_MATIERES:
    element.setdefault("aliases", [])
    element.setdefault("active", True)


def obtenir_catalogue():
    """Retourne une copie du catalogue pour éviter les modifications accidentelles."""
    return deepcopy(CATALOGUE_MATIERES)


def trouver_matiere(identifiant: str):
    """Recherche un élément par son identifiant ou l'un de ses alias."""
    if not identifiant:
        return None

    valeur = identifiant.strip().lower()

    for element in CATALOGUE_MATIERES:
        if element["id"].lower() == valeur:
            return deepcopy(element)

        if valeur in [alias.lower() for alias in element.get("aliases", [])]:
            return deepcopy(element)

    return None

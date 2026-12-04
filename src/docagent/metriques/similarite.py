"""Fonctions mathematiques pures de distance et de similarite (INV-18)."""

import math
import re

MOTIF_JETON_SIMILARITE: re.Pattern[str] = re.compile(r"[a-zA-Z0-9\u00c0-\u017f]+")


def calculer_distance_levenshtein(chaine_a: str, chaine_b: str) -> int:
    """Calcule la distance d'edition de Levenshtein exacte en points de code Unicode.

    Proprietes garanties : d(s, s) == 0, symetrie, inegalite triangulaire, entier >= 0.
    """
    if chaine_a == chaine_b:
        return 0
    if not chaine_a:
        return len(chaine_b)
    if not chaine_b:
        return len(chaine_a)
    if len(chaine_a) < len(chaine_b):
        chaine_a, chaine_b = chaine_b, chaine_a

    n: int = len(chaine_b)
    ligne_prec: list[int] = list(range(n + 1))
    for i, car_a in enumerate(chaine_a, 1):
        ligne_cour: list[int] = [i] + [0] * n
        for j, car_b in enumerate(chaine_b, 1):
            cout: int = 0 if car_a == car_b else 1
            ligne_cour[j] = min(
                ligne_prec[j] + 1,
                ligne_cour[j - 1] + 1,
                ligne_prec[j - 1] + cout,
            )
        ligne_prec = ligne_cour
    return ligne_prec[n]


def calculer_ratio_edition(original: str, propose: str) -> float:
    """Calcule le ratio normalise de Levenshtein dans [0.0, 1.0] (TESTING.md §A.5).

    Deux chaines vides donnent 0.0. Aucun NaN ni infini n'est jamais produit.
    """
    if not original and not propose:
        return 0.0
    distance: int = calculer_distance_levenshtein(original, propose)
    denominateur: int = max(len(original), len(propose))
    ratio: float = distance / denominateur
    return min(1.0, max(0.0, ratio))


def calculer_similarite_edition(chaine_a: str, chaine_b: str) -> float:
    """Retourne la similarite normalisee 1 - ratio_edition dans [0.0, 1.0]."""
    return min(1.0, max(0.0, 1.0 - calculer_ratio_edition(chaine_a, chaine_b)))


def calculer_similarite_cosinus(
    vecteur_requete: list[float],
    vecteur_document: list[float],
    seuil_norme: float = 1e-12,
) -> float:
    """Calcule la similarite cosinus entre deux vecteurs reels dans [-1.0, 1.0].

    Leve ValueError explicite si les dimensions different, si un vecteur est vide,
    contient NaN/infini, ou si sa norme euclidienne est inferieure ou egale au seuil.
    """
    if seuil_norme <= 0.0 or not math.isfinite(seuil_norme):
        raise ValueError("Le seuil de norme minimale doit etre strictement positif et fini.")
    if not vecteur_requete or not vecteur_document:
        raise ValueError("Les vecteurs ne doivent pas etre vides.")
    if len(vecteur_requete) != len(vecteur_document):
        raise ValueError("Les deux vecteurs doivent avoir la meme dimension.")
    if any(not math.isfinite(x) for x in vecteur_requete) or any(
        not math.isfinite(y) for y in vecteur_document
    ):
        raise ValueError("Les vecteurs ne doivent contenir ni NaN ni infini.")

    norme_a: float = math.hypot(*vecteur_requete)
    norme_b: float = math.hypot(*vecteur_document)
    if norme_a <= seuil_norme or norme_b <= seuil_norme:
        raise ValueError("Similarite cosinus non definie pour un vecteur de norme nulle.")

    produit: float = sum(a * b for a, b in zip(vecteur_requete, vecteur_document))
    cosinus: float = produit / (norme_a * norme_b)
    return min(1.0, max(-1.0, cosinus))


def calculer_similarite_jaccard(texte_a: str, texte_b: str) -> float:
    """Calcule l'indice de Jaccard sur les ensembles de jetons dans [0.0, 1.0]."""
    jetons_a: set[str] = {m.group(0).lower() for m in MOTIF_JETON_SIMILARITE.finditer(texte_a)}
    jetons_b: set[str] = {m.group(0).lower() for m in MOTIF_JETON_SIMILARITE.finditer(texte_b)}
    if not jetons_a and not jetons_b:
        return 1.0
    if not jetons_a or not jetons_b:
        return 0.0
    return len(jetons_a & jetons_b) / len(jetons_a | jetons_b)

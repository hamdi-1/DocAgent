"""Module de fonctions mathematiques et metriques pures (ARCHITECTURE.md §3)."""

from docagent.metriques.similarite import (
    calculer_distance_levenshtein,
    calculer_ratio_edition,
    calculer_similarite_cosinus,
    calculer_similarite_edition,
    calculer_similarite_jaccard,
)

__all__ = [
    "calculer_distance_levenshtein",
    "calculer_ratio_edition",
    "calculer_similarite_cosinus",
    "calculer_similarite_edition",
    "calculer_similarite_jaccard",
]

"""Erreurs applicatives typees conformes au contrat API."""

from typing import Any


class ErreurDocAgent(Exception):
    """Exception metier traduite en reponse JSON uniforme par l'API."""

    def __init__(
        self,
        code: str,
        statut_http: int,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        """Initialise une erreur applicative sans exposer de secret ni de contenu."""
        super().__init__(message)
        self.code: str = code
        self.statut_http: int = statut_http
        self.message: str = message
        self.details: list[dict[str, Any]] = details or []


class ErreurConfiguration(Exception):
    """Erreur levee au demarrage si un fichier YAML de configuration est invalide."""

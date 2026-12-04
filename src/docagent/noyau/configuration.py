"""Chargement et validation stricte des trois fichiers YAML de configuration (DEC-006)."""

from pathlib import Path
from typing import Any
import yaml
from pydantic import BaseModel, Field, ValidationError

from docagent.noyau.erreurs import ErreurConfiguration


class ConfigurationRegles(BaseModel):
    """Regles metier, langue, glossaire et enumerations fermees."""

    langue: str = Field(..., min_length=2)
    theme: str = Field(..., min_length=1)
    glossaire: dict[str, str] = Field(default_factory=dict)
    categories_autorisees: list[str] = Field(..., min_length=1)
    gravites_autorisees: list[str] = Field(..., min_length=1)


class ConfigurationFournisseur(BaseModel):
    """Parametres d'un fournisseur sans secret."""

    actif: bool = True
    mode: str = Field(..., pattern="^(complet|heuristique)$")


class ConfigurationModeles(BaseModel):
    """Ordre de repli et declaration des fournisseurs (DEC-005)."""

    ordre_repli: list[str] = Field(..., min_length=1)
    fournisseurs: dict[str, ConfigurationFournisseur] = Field(default_factory=dict)


class ConfigurationPipeline(BaseModel):
    """Bornes numeriques experimentales du pipeline (M-08)."""

    taille_max_fichier_octets: int = Field(..., ge=1)
    nombre_max_segments: int = Field(..., ge=1)
    longueur_max_segment_caracteres: int = Field(..., ge=50)
    pagination_limite_defaut: int = Field(..., ge=1)
    pagination_limite_max: int = Field(..., ge=1)
    recherche_k_defaut: int = Field(..., ge=1)
    recherche_k_max: int = Field(..., ge=1)
    ratio_edition_alerte: float = Field(..., ge=0.0, le=1.0)
    duree_max_analyse_secondes: float = Field(..., gt=0.0)
    iterations_max_boucle: int = Field(..., ge=1)
    gemini_delai_max_secondes: float = Field(default=20.0, gt=0.0, le=60.0)
    gemini_nombre_max_sources: int = Field(default=12, ge=1, le=50)
    gemini_nombre_max_propositions: int = Field(default=12, ge=1, le=50)
    limite_sessions_par_minute: int = Field(default=30, ge=1)
    limite_imports_session_par_heure: int = Field(default=10, ge=1)
    limite_imports_global_par_jour: int = Field(default=100, ge=1)
    limite_analyses_session_par_jour: int = Field(default=10, ge=1)
    limite_analyses_global_par_jour: int = Field(default=100, ge=1)
    limite_ecritures_session_par_minute: int = Field(default=90, ge=1)


class ConfigurationGlobale(BaseModel):
    """Agregation validee des trois fichiers de configuration."""

    regles: ConfigurationRegles
    modeles: ConfigurationModeles
    pipeline: ConfigurationPipeline


def _lire_yaml(chemin: Path) -> dict[str, Any]:
    """Lit un fichier YAML et verifie qu'il represente un dictionnaire."""
    if not chemin.is_file():
        raise ErreurConfiguration(f"Fichier de configuration manquant : {chemin.name}")
    try:
        donnees: Any = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ErreurConfiguration(f"YAML invalide dans {chemin.name}") from exc
    if not isinstance(donnees, dict):
        raise ErreurConfiguration(f"Contenu YAML attendu sous forme d'objet dans {chemin.name}")
    return donnees


def charger_configuration(dossier_config: Path) -> ConfigurationGlobale:
    """Charge et valide domain_rules.yaml, models.yaml et pipeline.yaml."""
    regles_brutes: dict[str, Any] = _lire_yaml(dossier_config / "domain_rules.yaml")
    modeles_bruts: dict[str, Any] = _lire_yaml(dossier_config / "models.yaml")
    pipeline_brut: dict[str, Any] = _lire_yaml(dossier_config / "pipeline.yaml")
    try:
        config = ConfigurationGlobale(
            regles=ConfigurationRegles(**regles_brutes),
            modeles=ConfigurationModeles(**modeles_bruts),
            pipeline=ConfigurationPipeline(**pipeline_brut),
        )
    except ValidationError as exc:
        raise ErreurConfiguration(f"Configuration invalide : {exc}") from exc
    if config.pipeline.pagination_limite_defaut > config.pipeline.pagination_limite_max:
        raise ErreurConfiguration("pagination_limite_defaut depasse pagination_limite_max")
    if config.pipeline.recherche_k_defaut > config.pipeline.recherche_k_max:
        raise ErreurConfiguration("recherche_k_defaut depasse recherche_k_max")
    return config

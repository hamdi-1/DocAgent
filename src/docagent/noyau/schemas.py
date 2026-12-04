"""Schemas Pydantic conformes a API_CONTRACT.md (cles en francais sans accents)."""

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


def horodatage_utc() -> str:
    """Retourne l'horodatage courant au format ISO 8601 UTC."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Document(BaseModel):
    """Metadonnees d'un document importe."""

    doc_id: str
    version_courante: int
    format_origine: Literal["txt", "md"]
    titre: str | None = None
    cree_le: str
    langue: str | None = None
    avertissements: list[str] = Field(default_factory=list)


class NoeudSection(BaseModel):
    """Entree de la hierarchie des sections d'une version."""

    titre: str
    niveau: int
    chemin_section: list[str]


class Version(BaseModel):
    """Version immuable d'un document."""

    doc_id: str
    version: int
    cree_le: str
    hash: str
    est_structurelle: bool = False
    hierarchie: list[NoeudSection] = Field(default_factory=list)
    contenu: str | None = None


class PositionSource(BaseModel):
    """Position d'un segment dans le texte source original."""

    debut: int
    fin: int
    paragraphe: int | None = None


class Segment(BaseModel):
    """Unite de texte stable dans une version et tracable vers la source."""

    segment_id: str
    doc_id: str
    version: int
    chemin_section: list[str] = Field(default_factory=list)
    ordre: int
    texte: str
    hash_contenu: str
    position_source: PositionSource


class Preuve(BaseModel):
    """Passage du document cite a l'appui d'une proposition ou d'un constat."""

    segment_id: str
    extrait: str
    rang_dense: int | None = None
    rang_lexical: int | None = None
    score_fusion: float


class PositionExtrait(BaseModel):
    """Bornes en points de code Unicode dans le texte normalise du segment."""

    debut: int
    fin: int


class DetailStructurel(BaseModel):
    """Description precise d'une proposition structurelle consultative."""

    operation: Literal[
        "fusion",
        "scission",
        "deplacement",
        "ajout_section",
        "suppression_section",
        "changement_niveau_titre",
    ]
    segments_cibles: list[str] = Field(default_factory=list)
    chemin_section_cible: list[str] | None = None
    apercu_structure: str


class EntreeHistorique(BaseModel):
    """Trace d'une transition d'etat d'une proposition."""

    etat: str
    motif: str
    horodatage: str
    acteur: Literal["agent", "verificateur", "utilisateur", "systeme"]


EtatProposition = Literal[
    "en_attente",
    "acceptee",
    "refusee",
    "obsolete",
    "appliquee",
    "ecartee_par_verification",
]


class Proposition(BaseModel):
    """Proposition de modification soumise a validation humaine."""

    proposition_id: str
    doc_id: str
    version_base: int
    segment_id: str | None = None
    extrait_original: str | None = None
    position_extrait: PositionExtrait | None = None
    texte_propose: str
    detail_structurel: DetailStructurel | None = None
    justification: str
    categorie: str
    gravite: Literal["information", "mineure", "majeure", "critique"]
    portee: Literal["textuelle", "structurelle"]
    preuves: list[Preuve] = Field(default_factory=list)
    niveau_confiance: Literal["faible", "moyenne", "elevee"]
    agent_emetteur: str
    mode_traitement: Literal["complet", "heuristique"]
    groupe_conflit: str | None = None
    drapeaux_revue: list[str] = Field(default_factory=list)
    etat: EtatProposition
    historique: list[EntreeHistorique] = Field(default_factory=list)


class Constat(BaseModel):
    """Observation d'un agent appuyee sur des preuves."""

    constat_id: str
    agent_emetteur: str
    description: str
    preuves: list[Preuve] = Field(default_factory=list)
    propositions_liees: list[str] = Field(default_factory=list)


class ResultatAgent(BaseModel):
    """Resultat interne d'un agent avec son mode d'execution reel."""

    propositions: list[Proposition] = Field(default_factory=list)
    constats: list[Constat] = Field(default_factory=list)
    mode_traitement: Literal["complet", "heuristique"]
    code_degradation: str | None = None


class TacheAnalyse(BaseModel):
    """Etat d'execution d'une tache dans une analyse."""

    nom: str
    etat: Literal["en_attente", "en_cours", "terminee", "echec", "annulee", "ignoree"]
    mode_traitement: Literal["complet", "heuristique"]
    erreur: dict[str, Any] | None = None


class Analyse(BaseModel):
    """Suivi d'une analyse multi-agents sur une version."""

    analyse_id: str
    doc_id: str
    version: int
    etat: Literal[
        "en_attente",
        "en_cours",
        "terminee",
        "terminee_avec_erreurs_partielles",
        "annulee",
        "echouee",
    ]
    mode_traitement: Literal["complet", "heuristique"]
    taches: list[TacheAnalyse] = Field(default_factory=list)
    propositions_emises: int = 0
    constats: list[Constat] = Field(default_factory=list)
    synthese: str | None = None
    bornes_atteintes: list[str] = Field(default_factory=list)
    debut: str
    fin: str | None = None


class RecommandationConflit(BaseModel):
    """Recommandation non contraignante du Verificateur sur un groupe de conflit."""

    option_privilegiee: str | None = None
    ordre_suggere: list[str] = Field(default_factory=list)
    motif: str


class GroupeConflit(BaseModel):
    """Groupe de propositions chevauchantes ou redondantes."""

    groupe_id: str
    type: Literal["recouvrement_textuel", "conflit_structurel", "doublon"]
    propositions: list[str]
    recommandation: RecommandationConflit | None = None


class BlocDiff(BaseModel):
    """Bloc elementaire d'un diff lisible."""

    type: Literal["egal", "ajout", "suppression", "remplacement"]
    segment_id: str | None = None
    avant: str
    apres: str


class Diff(BaseModel):
    """Diff structure entre deux versions ou pour une simulation."""

    version_source: int
    version_cible: int | None = None
    blocs: list[BlocDiff] = Field(default_factory=list)


class ElementRecherche(BaseModel):
    """Segment classe lors d'une recherche d'inspection."""

    segment_id: str
    extrait: str
    rang_dense: int | None = None
    rang_lexical: int | None = None
    score_fusion: float


class ResultatRecherche(BaseModel):
    """Reponse de la route de recherche d'inspection."""

    version: int
    mode_traitement: Literal["complet", "heuristique"]
    elements: list[ElementRecherche] = Field(default_factory=list)


class Sante(BaseModel):
    """Etat du service expose sur /v1/sante sans secret."""

    statut: Literal["ok", "degrade"]
    modes_disponibles: list[str]
    horodatage: str


class RequeteAnalyse(BaseModel):
    """Corps de POST /v1/documents/{doc_id}/analyses."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(..., ge=1)
    agents: list[str] | None = Field(default=None, max_length=20)


class RequeteDecision(BaseModel):
    """Corps de POST /v1/propositions/{proposition_id}/decision."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepter", "refuser", "remettre_en_attente"]
    commentaire: str | None = Field(default=None, max_length=2000)


class RequeteApplication(BaseModel):
    """Corps de POST /v1/documents/{doc_id}/applications."""

    model_config = ConfigDict(extra="forbid")

    version_attendue: int = Field(..., ge=1)
    propositions: list[str] = Field(..., min_length=1, max_length=500)
    simulation: bool = True


class RequeteRecherche(BaseModel):
    """Corps de POST /v1/documents/{doc_id}/recherche."""

    model_config = ConfigDict(extra="forbid")

    requete: str = Field(..., min_length=1, max_length=2000)
    k: int | None = Field(default=None, ge=1)
    version: int | None = Field(default=None, ge=1)


class RapportPropositionApplication(BaseModel):
    """Resultat de verification d'applicabilite pour une proposition."""

    proposition_id: str
    applicable: bool
    codes_refus: list[str] = Field(default_factory=list)


class ResultatApplication(BaseModel):
    """Reponse de simulation ou d'application reussie."""

    simulation: bool
    applicable: bool
    rapport: list[RapportPropositionApplication] = Field(default_factory=list)
    diff: Diff | None = None
    nouvelle_version: int | None = None


class ReponsePaginee(BaseModel):
    """Enveloppe de pagination par curseur opaque."""

    elements: list[Any]
    suivant: str | None = None


class CorpsErreur(BaseModel):
    """Structure uniforme d'erreur API (§8)."""

    code: str
    message: str
    details: list[dict[str, Any]] = Field(default_factory=list)
    requete_id: str


class ReponseErreur(BaseModel):
    """Enveloppe JSON de toute erreur HTTP."""

    erreur: CorpsErreur

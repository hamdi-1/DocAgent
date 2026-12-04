"""Validation, normalisation Unicode NFC et ingestion de documents TXT/Markdown."""

import hashlib
import re
import unicodedata
import uuid

from docagent.noyau.configuration import ConfigurationGlobale
from docagent.noyau.erreurs import ErreurDocAgent
from docagent.noyau.schemas import Document, NoeudSection, Version, horodatage_utc

EXTENSIONS_AUTORISEES: frozenset[str] = frozenset({"txt", "md"})
CARACTERES_BIDI: frozenset[str] = frozenset(
    {
        "\u200e", "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
        "\u2066", "\u2067", "\u2068", "\u2069",
    }
)
CARACTERES_ZERO_LARGEUR: frozenset[str] = frozenset(
    {"\u200b", "\u200c", "\u200d", "\ufeff"}
)
MOTIF_TITRE_MD: re.Pattern[str] = re.compile(
    r"^[ ]{0,3}(#{1,6})\s+(.+?)(?:\s+#+\s*)?$"
)
MOTIF_CLOTURE_CODE_MD: re.Pattern[str] = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")


def normaliser_avec_correspondance(
    texte_source: str,
) -> tuple[str, list[int], list[str]]:
    """Normalise un texte en NFC (et fins de ligne en LF) avec correspondance exacte.

    Retourne (texte_normalise, correspondance, avertissements) ou `correspondance`
    contient `len(texte_normalise) + 1` offsets croissants dans `texte_source`.
    """
    avertissements: list[str] = []
    if any(c in CARACTERES_BIDI for c in texte_source):
        avertissements.append("caracteres_bidi_detectes")
    if any(c in CARACTERES_ZERO_LARGEUR for c in texte_source):
        avertissements.append("caracteres_zero_largeur_detectes")
    if any(
        unicodedata.category(c) == "Cc" and c not in ("\n", "\r", "\t")
        for c in texte_source
    ):
        avertissements.append("caracteres_controle_detectes")

    morceaux_norm: list[str] = []
    correspondance: list[int] = []
    i: int = 0
    n: int = len(texte_source)
    while i < n:
        car: str = texte_source[i]
        if car == "\r":
            morceaux_norm.append("\n")
            correspondance.append(i)
            if i + 1 < n and texte_source[i + 1] == "\n":
                i += 2
            else:
                i += 1
            continue
        if car == "\n":
            morceaux_norm.append("\n")
            correspondance.append(i)
            i += 1
            continue

        j: int = i + 1
        groupe_norm: str = unicodedata.normalize("NFC", car)
        while j < n and texte_source[j] not in ("\r", "\n"):
            suiv: str = texte_source[j]
            if unicodedata.combining(suiv) != 0:
                j += 1
                groupe_norm = unicodedata.normalize("NFC", texte_source[i:j])
                continue
            # Verifie si `suiv` fusionne avec le groupe courant sous NFC (ex. Hangul/paires)
            fusion_test: str = unicodedata.normalize("NFC", texte_source[i : j + 1])
            if fusion_test != groupe_norm + unicodedata.normalize("NFC", suiv):
                j += 1
                groupe_norm = fusion_test
                continue
            break

        if len(groupe_norm) == 1:
            correspondance.append(i)
        else:
            # Tente de mapper chaque point de code du groupe normalise s'il est separable
            offsets_groupe: list[int] = [i]
            cur_src: int = i
            for idx_norm in range(1, len(groupe_norm)):
                trouve_coupure: int | None = None
                for k in range(cur_src + 1, j):
                    if unicodedata.combining(texte_source[k]) == 0 or (
                        unicodedata.normalize("NFC", texte_source[i:k])
                        == groupe_norm[:idx_norm]
                        and unicodedata.normalize("NFC", texte_source[k:j])
                        == groupe_norm[idx_norm:]
                    ):
                        if (
                            unicodedata.normalize("NFC", texte_source[i:k])
                            == groupe_norm[:idx_norm]
                            and unicodedata.normalize("NFC", texte_source[k:j])
                            == groupe_norm[idx_norm:]
                        ):
                            trouve_coupure = k
                            break
                if trouve_coupure is not None:
                    offsets_groupe.append(trouve_coupure)
                    cur_src = trouve_coupure
                else:
                    # Reordonnancement canonique non separable : empeche toute coupe interne
                    offsets_groupe.append(i)
            correspondance.extend(offsets_groupe)

        morceaux_norm.append(groupe_norm)
        i = j

    correspondance.append(n)
    return "".join(morceaux_norm), correspondance, avertissements


def extraire_hierarchie(texte: str) -> tuple[str | None, list[NoeudSection]]:
    """Extrait la hierarchie des titres Markdown hors blocs de code clotures."""
    hierarchie: list[NoeudSection] = []
    pile: list[tuple[int, str]] = []
    titre_principal: str | None = None
    cloture_active: str | None = None

    for ligne in texte.splitlines():
        m_code = MOTIF_CLOTURE_CODE_MD.match(ligne)
        if m_code:
            marqueur = m_code.group(1)
            if cloture_active is None:
                cloture_active = marqueur[0] * len(marqueur)
            elif ligne.lstrip().startswith(cloture_active[0] * len(cloture_active)):
                cloture_active = None
            continue
        if cloture_active is not None:
            continue

        m = MOTIF_TITRE_MD.match(ligne)
        if not m:
            continue
        niveau: int = len(m.group(1))
        titre: str = unicodedata.normalize("NFC", m.group(2).strip())
        if titre_principal is None:
            titre_principal = titre
        while pile and pile[-1][0] >= niveau:
            pile.pop()
        pile.append((niveau, titre))
        hierarchie.append(
            NoeudSection(
                titre=titre,
                niveau=niveau,
                chemin_section=[t for _, t in pile],
            )
        )
    return titre_principal, hierarchie


def calculer_hash(texte: str) -> str:
    """Calcule l'empreinte SHA-256 d'un texte UTF-8."""
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def valider_nom_fichier_import(nom_fichier: str) -> str:
    """Valide le nom et retourne l'extension autorisee avant lecture complete."""
    if "\x00" in nom_fichier:
        raise ErreurDocAgent(
            "FICHIER_MALFORME",
            422,
            "Le nom de fichier contient des caracteres invalides.",
        )
    nom_base: str = nom_fichier.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not nom_base or "." not in nom_base:
        raise ErreurDocAgent(
            "FORMAT_NON_SUPPORTE",
            415,
            "Format de fichier non reconnu (seuls .txt et .md sont pris en charge).",
        )
    radical, ext_brute = nom_base.rsplit(".", 1)
    if not radical.strip():
        raise ErreurDocAgent(
            "FICHIER_MALFORME",
            422,
            "Le nom de fichier est malforme.",
        )
    extension: str = ext_brute.lower()
    if extension not in EXTENSIONS_AUTORISEES:
        raise ErreurDocAgent(
            "FORMAT_NON_SUPPORTE",
            415,
            "Format non pris en charge (seuls .txt et .md sont pris en charge).",
        )
    return extension


def ingerer_document(
    nom_fichier: str,
    contenu_octets: bytes,
    configuration: ConfigurationGlobale,
) -> tuple[Document, Version, str]:
    """Valide et ingere un fichier TXT ou Markdown en produisant Document et Version 1."""
    extension: str = valider_nom_fichier_import(nom_fichier)
    if len(contenu_octets) > configuration.pipeline.taille_max_fichier_octets:
        raise ErreurDocAgent(
            "FICHIER_TROP_GRAND",
            413,
            "La taille du fichier depasse la limite configuree.",
        )
    if len(contenu_octets) == 0:
        raise ErreurDocAgent(
            "FICHIER_MALFORME",
            422,
            "Le document importe est vide.",
        )
    if b"\x00" in contenu_octets:
        raise ErreurDocAgent(
            "FICHIER_MALFORME",
            422,
            "Le fichier contient des octets nuls non textuels.",
        )
    try:
        texte_brut: str = contenu_octets.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ErreurDocAgent(
            "FICHIER_MALFORME",
            422,
            "Le fichier n'est pas un texte UTF-8 valide.",
        ) from exc

    # Retrait propre d'un eventuel BOM UTF-8 initial (U+FEFF en position 0 uniquement)
    texte_source: str = texte_brut[1:] if texte_brut.startswith("\ufeff") else texte_brut
    if not texte_source.strip():
        raise ErreurDocAgent(
            "FICHIER_MALFORME",
            422,
            "Le document importe est vide.",
        )

    _, _, avertissements = normaliser_avec_correspondance(texte_source)
    titre, hierarchie = extraire_hierarchie(texte_source)
    doc_id: str = f"doc_{uuid.uuid4().hex[:12]}"
    maintenant: str = horodatage_utc()

    document = Document(
        doc_id=doc_id,
        version_courante=1,
        format_origine=extension,  # type: ignore[arg-type]
        titre=titre,
        cree_le=maintenant,
        langue=configuration.regles.langue,
        avertissements=avertissements,
    )
    version = Version(
        doc_id=doc_id,
        version=1,
        cree_le=maintenant,
        hash=calculer_hash(texte_source),
        est_structurelle=False,
        hierarchie=hierarchie,
        contenu=texte_source,
    )
    return document, version, texte_source

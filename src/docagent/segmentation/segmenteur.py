"""Decoupage structurel en segments stables avec correspondance exacte vers la source."""

import hashlib
import re
import unicodedata

from docagent.ingestion.lecteur import (
    MOTIF_CLOTURE_CODE_MD,
    MOTIF_TITRE_MD,
    calculer_hash,
    normaliser_avec_correspondance,
)
from docagent.noyau.configuration import ConfigurationGlobale
from docagent.noyau.erreurs import ErreurDocAgent
from docagent.noyau.schemas import PositionSource, Segment

MOTIF_LIGNE: re.Pattern[str] = re.compile(r"[^\r\n]*(?:\r\n|\r|\n|$)")


def _construire_segment_id(chemin_section: list[str], ordre: int) -> str:
    """Derive un identifiant stable a partir de la position structurelle (DEC-108)."""
    cle: str = f"{'/'.join(chemin_section)}#{ordre}"
    empreinte: str = hashlib.sha1(cle.encode("utf-8")).hexdigest()[:10]
    return f"seg_{ordre}_{empreinte}"


def _decouper_plage_longue(
    texte_source: str,
    debut_bloc: int,
    fin_bloc: int,
    longueur_max: int,
) -> list[tuple[int, int]]:
    """Decoupe une plage trop longue en sous-plages source valides sans couper d'accents."""
    if fin_bloc - debut_bloc <= longueur_max:
        return [(debut_bloc, fin_bloc)]

    plages: list[tuple[int, int]] = []
    curseur: int = debut_bloc
    while curseur < fin_bloc:
        while curseur < fin_bloc and texte_source[curseur] in (" ", "\t", "\r", "\n"):
            curseur += 1
        if curseur >= fin_bloc:
            break
        if fin_bloc - curseur <= longueur_max:
            plages.append((curseur, fin_bloc))
            break

        limite: int = curseur + longueur_max
        coupure: int = -1
        for pos in range(limite, curseur, -1):
            if texte_source[pos - 1] in (" ", "\t", "\n"):
                coupure = pos - 1
                if coupure > curseur and texte_source[coupure - 1] == "\r":
                    coupure -= 1
                break

        if coupure <= curseur:
            coupure = limite
            while coupure < fin_bloc and unicodedata.combining(texte_source[coupure]) != 0:
                coupure += 1
            if (
                coupure > curseur
                and coupure < fin_bloc
                and texte_source[coupure - 1] == "\r"
                and texte_source[coupure] == "\n"
            ):
                coupure -= 1

        fin_tranche: int = coupure
        while fin_tranche > curseur and texte_source[fin_tranche - 1] in (" ", "\t", "\r", "\n"):
            fin_tranche -= 1
        if fin_tranche <= curseur:
            fin_tranche = coupure

        plages.append((curseur, fin_tranche))
        curseur = coupure
    return plages


def segmenter_version(
    doc_id: str,
    version: int,
    texte_source: str,
    configuration: ConfigurationGlobale,
) -> tuple[list[Segment], dict[str, list[int]]]:
    """Decoupe le texte source (LF ou CRLF) en segments NFC avec correspondances exactes."""
    segments: list[Segment] = []
    correspondances: dict[str, list[int]] = {}
    pile_titres: list[tuple[int, str]] = []
    ordre_global: int = 0
    longueur_max: int = configuration.pipeline.longueur_max_segment_caracteres

    debut_para: int | None = None
    fin_para: int | None = None
    cloture_code: str | None = None

    def _emettre_paragraphe_en_cours() -> None:
        nonlocal debut_para, fin_para, ordre_global
        if debut_para is None or fin_para is None or fin_para <= debut_para:
            debut_para = None
            fin_para = None
            return

        chemin_actuel: list[str] = [t for _, t in pile_titres]
        sous_plages = _decouper_plage_longue(
            texte_source, debut_para, fin_para, longueur_max
        )
        debut_para = None
        fin_para = None

        for deb_s, fin_s in sous_plages:
            tranche_brute: str = texte_source[deb_s:fin_s]
            if not tranche_brute.strip():
                continue
            ordre_global += 1
            if ordre_global > configuration.pipeline.nombre_max_segments:
                raise ErreurDocAgent(
                    "LIMITE_DEPASSEE",
                    422,
                    "Le nombre de segments depasse la limite configuree.",
                )
            texte_norm, corr_locale, _ = normaliser_avec_correspondance(tranche_brute)
            segment_id: str = _construire_segment_id(chemin_actuel, ordre_global)
            segments.append(
                Segment(
                    segment_id=segment_id,
                    doc_id=doc_id,
                    version=version,
                    chemin_section=list(chemin_actuel),
                    ordre=ordre_global,
                    texte=texte_norm,
                    hash_contenu=calculer_hash(texte_norm),
                    position_source=PositionSource(
                        debut=deb_s,
                        fin=fin_s,
                        paragraphe=ordre_global,
                    ),
                )
            )
            correspondances[segment_id] = corr_locale

    longueur_totale: int = len(texte_source)
    for match in MOTIF_LIGNE.finditer(texte_source):
        if match.start() == longueur_totale and match.group(0) == "":
            break
        debut_l: int = match.start()
        brut_l: str = match.group(0)
        if brut_l.endswith("\r\n"):
            contenu_l: str = brut_l[:-2]
            fin_contenu_l: int = match.end() - 2
        elif brut_l.endswith("\n") or brut_l.endswith("\r"):
            contenu_l = brut_l[:-1]
            fin_contenu_l = match.end() - 1
        else:
            contenu_l = brut_l
            fin_contenu_l = match.end()

        m_code = MOTIF_CLOTURE_CODE_MD.match(contenu_l)
        if m_code:
            marqueur = m_code.group(1)
            if cloture_code is None:
                _emettre_paragraphe_en_cours()
                cloture_code = marqueur[0] * len(marqueur)
                debut_para = debut_l
                fin_para = fin_contenu_l
            elif contenu_l.lstrip().startswith(cloture_code[0] * len(cloture_code)):
                cloture_code = None
                if debut_para is None:
                    debut_para = debut_l
                fin_para = fin_contenu_l
                _emettre_paragraphe_en_cours()
            else:
                if debut_para is None:
                    debut_para = debut_l
                fin_para = fin_contenu_l
            continue

        if cloture_code is None:
            if not contenu_l.strip():
                _emettre_paragraphe_en_cours()
                continue

            m_titre = MOTIF_TITRE_MD.match(contenu_l)
            if m_titre:
                _emettre_paragraphe_en_cours()
                niveau: int = len(m_titre.group(1))
                titre: str = unicodedata.normalize("NFC", m_titre.group(2).strip())
                while pile_titres and pile_titres[-1][0] >= niveau:
                    pile_titres.pop()
                pile_titres.append((niveau, titre))
                continue

        if debut_para is None:
            debut_para = debut_l
        fin_para = fin_contenu_l

    _emettre_paragraphe_en_cours()

    if not segments and texte_source.strip():
        deb_fb: int = 0
        fin_fb: int = len(texte_source)
        while fin_fb > deb_fb and texte_source[fin_fb - 1] in ("\r", "\n"):
            fin_fb -= 1
        texte_norm, corr_locale, _ = normaliser_avec_correspondance(
            texte_source[deb_fb:fin_fb]
        )
        segment_id = _construire_segment_id([t for _, t in pile_titres], 1)
        segments.append(
            Segment(
                segment_id=segment_id,
                doc_id=doc_id,
                version=version,
                chemin_section=[t for _, t in pile_titres],
                ordre=1,
                texte=texte_norm,
                hash_contenu=calculer_hash(texte_norm),
                position_source=PositionSource(debut=deb_fb, fin=fin_fb, paragraphe=1),
            )
        )
        correspondances[segment_id] = corr_locale

    return segments, correspondances

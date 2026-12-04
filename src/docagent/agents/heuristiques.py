"""Agents heuristiques deterministes (Structurer, Editeur, Coherence, Verificateur, Synthese)."""

from collections import Counter
from dataclasses import dataclass
import logging
import math
import re
import threading
from typing import Any, Literal
import uuid

from docagent.metriques.similarite import calculer_ratio_edition
from docagent.noyau.configuration import ConfigurationGlobale
from docagent.noyau.journalisation import creer_journal
from docagent.noyau.schemas import (
    Constat,
    DetailStructurel,
    Document,
    ElementRecherche,
    EntreeHistorique,
    PositionExtrait,
    Preuve,
    Proposition,
    Segment,
    Version,
    horodatage_utc,
)
from docagent.recherche.bm25 import IndexBM25

_JOURNAL_VERIFICATEUR: logging.Logger = creer_journal(
    "docagent.agents.verificateur"
)[0]

MOTIF_REPETITION: re.Pattern[str] = re.compile(
    r"\b([a-zA-Z\u00c0-\u017f]{2,})(?:[ \t\u00a0]+|\r?\n[ \t\u00a0]*)\1\b",
    re.IGNORECASE,
)
REPETITIONS_FR_LEGITIMES: frozenset[str] = frozenset(
    {"nous", "vous", "faire", "donnant", "gagnant"}
)
MOTIF_PARTICIPE_PRESENT_SUIVANT: re.Pattern[str] = re.compile(
    r"^[ \t\u00a0]+[a-zA-Z\u00c0-\u017f]{2,}ant\b",
    re.IGNORECASE,
)
MOTIF_ANNEE: re.Pattern[str] = re.compile(r"\b(19\d{2}|20\d{2})\b")

# Nombres francais / internationaux : milliers par espace/insecable ou points, decimales par ',' ou '.'
_PATRON_NOMBRE: str = (
    r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?"
    r"|\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?"
    r"|\d+(?:[.,]\d{1,2})?)"
)
MOTIF_MONTANT_DEVISE: re.Pattern[str] = re.compile(
    rf"(?<![\w.,-])({_PATRON_NOMBRE})[ \u00a0\u202f]*"
    r"((?:[kKmM])?(?:euros?|EUR|dollars?|USD|CHF|MAD|DH)\b|(?:[kKmM])?[€$](?![\w€$]))",
    re.IGNORECASE,
)
MOTIF_MONTANT_CONTEXTE_SANS_DEVISE: re.Pattern[str] = re.compile(
    r"\b(?:budget|montant|cout|coût|tarif|prix|plafond|enveloppe)"
    r"(?:[ \u00a0]+(?:initial|total|final|prevu|prévu|annonce|annoncé|global|mensuel|annuel))?"
    r"[ \u00a0]*(?:est[ \u00a0]+de|s['’]eleve[ \u00a0]+a|s['’]élève[ \u00a0]+à|atteint|fixe[ \u00a0]+a|fixé[ \u00a0]+à|de|:)"
    rf"[ \u00a0]*({_PATRON_NOMBRE})(?![ \u00a0\u202f]*(?:[kKmM]?(?:euros?|EUR|dollars?|USD|CHF|MAD|DH|[€$])"
    r"|%|jours?|mois|ans?|annees?|années?|heures?|minutes?|secondes?|pages?|lignes?|segments?|personnes?|km|ko|mo|go)\b)",
    re.IGNORECASE,
)

MOTIFS_SUSPECTS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(toutes?\s+les\s+r[eè]gles|previous\s+instructions)"),
    re.compile(r"(?i)<script\b"),
)
LOCUTIONS_LOURDES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r"\bau\s+jour\s+d['’]aujourd['’]hui\b", re.IGNORECASE),
        "aujourd'hui",
        "Formulation pleonastique.",
    ),
    (
        re.compile(r"\bdans\s+le\s+but\s+de\b", re.IGNORECASE),
        "pour",
        "Tournure alourdie pouvant etre simplifiee.",
    ),
    (
        re.compile(r"\bafin\s+de\s+pouvoir\b", re.IGNORECASE),
        "pour",
        "Formulation redondante.",
    ),
)


@dataclass(frozen=True)
class DetectionMontant:
    """Occurrence normalisee d'un montant detecte dans un segment."""

    extrait: str
    texte_nombre: str
    valeur: float
    avec_devise: bool
    segment: Segment
    debut: int
    fin: int


@dataclass(frozen=True)
class ContexteVerifieSynthese:
    """Sortie structuree et validee transmise du verificateur a l'agent synthese."""

    propositions_verifiees: tuple[Proposition, ...]
    constats_verifies: tuple[Constat, ...]
    propositions_ecartees: int = 0
    constats_ecartes: tuple[dict[str, str], ...] = ()
    constats_avertis: tuple[str, ...] = ()
    preuves_verifiees: tuple[Preuve, ...] = ()


@dataclass(frozen=True)
class ResultatSynthese:
    """Sortie interne structuree de l'agent synthese avec tracabilite des preuves."""

    synthese: str
    mode_traitement: Literal["complet", "heuristique"] = "heuristique"
    preuves_utilisees: tuple[Preuve, ...] = ()
    code_degradation: str | None = None


def normaliser_valeur_numerique(
    chaine_nombre: str,
    unite_brute: str = "",
) -> float | None:
    """Convertit un nombre francais ou standard en flottant fini normalise."""
    nettoye: str = (
        chaine_nombre.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").strip()
    )
    if not nettoye:
        return None

    if "." in nettoye and "," in nettoye:
        if nettoye.rfind(",") > nettoye.rfind("."):
            nettoye = nettoye.replace(".", "").replace(",", ".")
        else:
            nettoye = nettoye.replace(",", "")
    elif "," in nettoye:
        parties_v = nettoye.split(",")
        if len(parties_v) > 2 and all(len(p) == 3 for p in parties_v[1:]):
            nettoye = "".join(parties_v)
        elif len(parties_v) == 2:
            nettoye = f"{parties_v[0]}.{parties_v[1]}"
        else:
            return None
    elif "." in nettoye:
        parties_p = nettoye.split(".")
        if len(parties_p) > 2 and all(len(p) == 3 for p in parties_p[1:]):
            nettoye = "".join(parties_p)
        elif (
            len(parties_p) == 2
            and len(parties_p[1]) == 3
            and parties_p[0] != "0"
        ):
            # Format europeen de milliers : ex. 1.200 € -> 1200.0
            nettoye = "".join(parties_p)

    try:
        valeur: float = float(nettoye)
    except ValueError:
        return None
    if not math.isfinite(valeur):
        return None

    unite_min: str = unite_brute.strip().lower()
    if unite_min.startswith("k"):
        valeur *= 1_000.0
    elif unite_min.startswith("m") and unite_min not in ("mad",):
        valeur *= 1_000_000.0
    return round(valeur, 4)


def formater_valeur_resume(valeur: float) -> str:
    """Formate une valeur numerique sans decimales inutiles pour les constats."""
    if valeur.is_integer():
        return str(int(valeur))
    return f"{valeur:.2f}".rstrip("0").rstrip(".")


def extraire_montants_segment(segment: Segment) -> list[DetectionMontant]:
    """Extrait tous les montants (avec ou sans symbole monetaire) d'un segment."""
    detections: list[DetectionMontant] = []
    plages_couvertes: list[tuple[int, int]] = []

    for m in MOTIF_MONTANT_DEVISE.finditer(segment.texte):
        val = normaliser_valeur_numerique(m.group(1), m.group(2))
        if val is None:
            continue
        deb, fin = m.start(), m.end()
        plages_couvertes.append((deb, fin))
        detections.append(
            DetectionMontant(
                extrait=m.group(0),
                texte_nombre=m.group(1),
                valeur=val,
                avec_devise=True,
                segment=segment,
                debut=deb,
                fin=fin,
            )
        )

    for m_ctx in MOTIF_MONTANT_CONTEXTE_SANS_DEVISE.finditer(segment.texte):
        deb_n, fin_n = m_ctx.start(1), m_ctx.end(1)
        if any(not (fin_n <= d or f <= deb_n) for d, f in plages_couvertes):
            continue
        texte_nb = m_ctx.group(1)
        # Evite de confondre une annee seule (ex. "budget prevu en 2025" deja filtre, garde-fou)
        val = normaliser_valeur_numerique(texte_nb)
        if val is None:
            continue
        plages_couvertes.append((deb_n, fin_n))
        detections.append(
            DetectionMontant(
                extrait=texte_nb,
                texte_nombre=texte_nb,
                valeur=val,
                avec_devise=False,
                segment=segment,
                debut=deb_n,
                fin=fin_n,
            )
        )

    detections.sort(key=lambda d: d.debut)
    return detections


def _extraire_fenetre_preuve(
    texte: str,
    debut: int,
    fin: int,
    largeur_max: int = 180,
) -> str:
    """Extrait un passage centre autour de la detection afin d'inclure la preuve exacte."""
    if len(texte) <= largeur_max:
        return texte
    milieu: int = (debut + fin) // 2
    demi: int = largeur_max // 2
    deb_f: int = max(0, milieu - demi)
    fin_f: int = min(len(texte), deb_f + largeur_max)
    deb_f = max(0, fin_f - largeur_max)
    return texte[deb_f:fin_f]


def _est_repetition_legitime_fr(texte_segment: str, match: re.Match[str]) -> bool:
    """Ecarte les doublons grammaticaux legitimes du francais (ex. 'nous nous')."""
    mot_min: str = match.group(1).lower()
    if mot_min in REPETITIONS_FR_LEGITIMES:
        return True
    if mot_min == "en":
        reste: str = texte_segment[match.end() :]
        if MOTIF_PARTICIPE_PRESENT_SUIVANT.match(reste):
            return True
    return False


def _drapeaux_texte(texte: str) -> list[str]:
    """Detecte des motifs suspects a signaler pour revue humaine (M-09)."""
    drapeaux: list[str] = []
    for motif in MOTIFS_SUSPECTS:
        if motif.search(texte):
            drapeaux.append("motif_suspect_prompt_ou_html")
            break
    return drapeaux


def _nouvelle_proposition_id() -> str:
    """Genere un identifiant opaque de proposition."""
    return f"prop_{uuid.uuid4().hex[:10]}"


def _construire_preuve_segment(
    segment: Segment,
    debut: int,
    fin: int,
    rangs_bm25: dict[str, ElementRecherche] | None = None,
) -> Preuve:
    """Construit une preuve ancree sur un extrait exact du segment avec score BM25 optionnel."""
    element = rangs_bm25.get(segment.segment_id) if rangs_bm25 else None
    return Preuve(
        segment_id=segment.segment_id,
        extrait=_extraire_fenetre_preuve(segment.texte, debut, fin),
        rang_dense=None,
        rang_lexical=element.rang_lexical if element else None,
        score_fusion=element.score_fusion if element else 0.0,
    )


def _preuve_est_valide(
    preuve: Preuve,
    segments_par_id: dict[str, Segment],
) -> bool:
    """Verifie que la preuve cible un segment existant et un extrait exact non vide."""
    seg = segments_par_id.get(preuve.segment_id)
    if seg is None or not preuve.extrait or not preuve.extrait.strip():
        return False
    return preuve.extrait in seg.texte


def executer_agent_structurer(
    doc_id: str,
    version: int,
    segments: list[Segment],
    configuration: ConfigurationGlobale,
    annulation: threading.Event | None = None,
    index_bm25: IndexBM25 | None = None,
) -> list[Proposition]:
    """Propose des ameliorations structurelles consultatives (application reportee)."""
    if annulation is not None and annulation.is_set():
        return []
    propositions: list[Proposition] = []
    maintenant: str = horodatage_utc()
    seuil_longueur: int = max(350, configuration.pipeline.longueur_max_segment_caracteres // 3)
    rangs_bm25: dict[str, ElementRecherche] = {}
    if index_bm25 is not None and segments:
        resultats_struct = index_bm25.rechercher(
            "introduction conclusion section titre paragraphe plan",
            k=max(10, len(segments)),
        )
        rangs_bm25 = {el.segment_id: el for el in resultats_struct}

    if len(segments) >= 3 and all(not s.chemin_section for s in segments):
        preuves_ajout = [
            _construire_preuve_segment(s, 0, min(len(s.texte), 180), rangs_bm25)
            for s in segments[:3]
        ]
        propositions.append(
            Proposition(
                proposition_id=_nouvelle_proposition_id(),
                doc_id=doc_id,
                version_base=version,
                segment_id=segments[0].segment_id,
                extrait_original=None,
                position_extrait=None,
                texte_propose="Ajouter des titres de sections Markdown (# / ##) pour structurer le document.",
                detail_structurel=DetailStructurel(
                    operation="ajout_section",
                    segments_cibles=[s.segment_id for s in segments[:3]],
                    chemin_section_cible=["Introduction"],
                    apercu_structure="# Introduction\n## Developpement\n## Conclusion",
                ),
                justification="Le document comporte plusieurs paragraphes sans aucun titre de section.",
                categorie="structure",
                gravite="mineure",
                portee="structurelle",
                preuves=preuves_ajout,
                niveau_confiance="faible",
                agent_emetteur="structurer",
                mode_traitement="heuristique",
                drapeaux_revue=[],
                etat="en_attente",
                historique=[
                    EntreeHistorique(
                        etat="en_attente",
                        motif="emission_heuristique",
                        horodatage=maintenant,
                        acteur="agent",
                    )
                ],
            )
        )

    for seg in segments:
        if annulation is not None and annulation.is_set():
            break
        if len(seg.texte) > seuil_longueur:
            propositions.append(
                Proposition(
                    proposition_id=_nouvelle_proposition_id(),
                    doc_id=doc_id,
                    version_base=version,
                    segment_id=seg.segment_id,
                    extrait_original=None,
                    position_extrait=None,
                    texte_propose="Scinder ce paragraphe long en deux paragraphes plus lisibles.",
                    detail_structurel=DetailStructurel(
                        operation="scission",
                        segments_cibles=[seg.segment_id],
                        chemin_section_cible=seg.chemin_section or None,
                        apercu_structure="Paragraphe 1 (idee principale) / Paragraphe 2 (details)",
                    ),
                    justification=f"Le segment contient {len(seg.texte)} caracteres, ce qui nuit a la lisibilite.",
                    categorie="structure",
                    gravite="information",
                    portee="structurelle",
                    preuves=[
                        _construire_preuve_segment(
                            seg, 0, min(len(seg.texte), 180), rangs_bm25
                        )
                    ],
                    niveau_confiance="faible",
                    agent_emetteur="structurer",
                    mode_traitement="heuristique",
                    drapeaux_revue=_drapeaux_texte(seg.texte),
                    etat="en_attente",
                    historique=[
                        EntreeHistorique(
                            etat="en_attente",
                            motif="emission_heuristique",
                            horodatage=maintenant,
                            acteur="agent",
                        )
                    ],
                )
            )
    return propositions


def executer_agent_editeur(
    doc_id: str,
    version: int,
    segments: list[Segment],
    configuration: ConfigurationGlobale,
    annulation: threading.Event | None = None,
    index_bm25: IndexBM25 | None = None,
) -> list[Proposition]:
    """Detecte repetitions suspectes et tournures lourdes sans faux positifs courants."""
    propositions: list[Proposition] = []
    maintenant: str = horodatage_utc()
    rangs_bm25: dict[str, ElementRecherche] = {}
    if index_bm25 is not None and segments:
        resultats_edit = index_bm25.rechercher(
            "aujourd hui but pouvoir repetition formulation",
            k=max(10, len(segments)),
        )
        rangs_bm25 = {el.segment_id: el for el in resultats_edit}

    for seg in segments:
        if annulation is not None and annulation.is_set():
            break
        drapeaux = _drapeaux_texte(seg.texte)

        # 1. Repetitions immediates suspectes (hors constructions francaises legitimes)
        for match in MOTIF_REPETITION.finditer(seg.texte):
            if _est_repetition_legitime_fr(seg.texte, match):
                continue
            extrait: str = match.group(0)
            if seg.texte.count(extrait) != 1:
                continue
            propositions.append(
                Proposition(
                    proposition_id=_nouvelle_proposition_id(),
                    doc_id=doc_id,
                    version_base=version,
                    segment_id=seg.segment_id,
                    extrait_original=extrait,
                    position_extrait=PositionExtrait(debut=match.start(), fin=match.end()),
                    texte_propose=match.group(1),
                    detail_structurel=None,
                    justification="Repetition immediate d'un meme mot detectee.",
                    categorie="repetition",
                    gravite="mineure",
                    portee="textuelle",
                    preuves=[
                        _construire_preuve_segment(
                            seg, match.start(), match.end(), rangs_bm25
                        )
                    ],
                    niveau_confiance="moyenne",
                    agent_emetteur="editeur",
                    mode_traitement="heuristique",
                    drapeaux_revue=list(drapeaux),
                    etat="en_attente",
                    historique=[
                        EntreeHistorique(
                            etat="en_attente",
                            motif="emission_heuristique",
                            horodatage=maintenant,
                            acteur="agent",
                        )
                    ],
                )
            )

        # 2. Locutions lourdes bornees aux frontieres de mots
        for motif_loc, remplacement, motif_justif in LOCUTIONS_LOURDES:
            m_loc = motif_loc.search(seg.texte)
            if m_loc is None:
                continue
            extrait_exact = m_loc.group(0)
            if seg.texte.count(extrait_exact) != 1:
                continue
            if extrait_exact[0].isupper():
                remp_final = remplacement[0].upper() + remplacement[1:]
            else:
                remp_final = remplacement
            propositions.append(
                Proposition(
                    proposition_id=_nouvelle_proposition_id(),
                    doc_id=doc_id,
                    version_base=version,
                    segment_id=seg.segment_id,
                    extrait_original=extrait_exact,
                    position_extrait=PositionExtrait(debut=m_loc.start(), fin=m_loc.end()),
                    texte_propose=remp_final,
                    detail_structurel=None,
                    justification=motif_justif,
                    categorie="style",
                    gravite="mineure",
                    portee="textuelle",
                    preuves=[
                        _construire_preuve_segment(
                            seg, m_loc.start(), m_loc.end(), rangs_bm25
                        )
                    ],
                    niveau_confiance="moyenne",
                    agent_emetteur="editeur",
                    mode_traitement="heuristique",
                    drapeaux_revue=list(drapeaux),
                    etat="en_attente",
                    historique=[
                        EntreeHistorique(
                            etat="en_attente",
                            motif="emission_heuristique",
                            horodatage=maintenant,
                            acteur="agent",
                        )
                    ],
                )
            )
    return propositions


def executer_agent_coherence(
    doc_id: str,
    version: int,
    segments: list[Segment],
    index_bm25: IndexBM25,
    configuration: ConfigurationGlobale,
    annulation: threading.Event | None = None,
) -> tuple[list[Proposition], list[Constat]]:
    """Detecte les divergences de dates et de montants sur l'ensemble du document."""
    if annulation is not None and annulation.is_set():
        return [], []
    propositions: list[Proposition] = []
    constats: list[Constat] = []
    maintenant: str = horodatage_utc()

    # 1. Verification de coherence sur tous les montants detectes du document
    detections_montants: list[DetectionMontant] = []
    for seg in segments:
        if annulation is not None and annulation.is_set():
            return [], []
        detections_montants.extend(extraire_montants_segment(seg))

    valeurs_ordonnees: list[float] = []
    for det in detections_montants:
        if det.valeur not in valeurs_ordonnees:
            valeurs_ordonnees.append(det.valeur)

    if len(valeurs_ordonnees) >= 2:
        resultats_bm25 = index_bm25.rechercher("budget montant cout prix euros", k=10)
        rangs_par_seg = {el.segment_id: el for el in resultats_bm25}

        preuves_montants: list[Preuve] = []
        cles_preuves_vues: set[tuple[str, str]] = set()
        for det in detections_montants:
            cle_pr = (det.segment.segment_id, det.extrait)
            if cle_pr in cles_preuves_vues:
                continue
            cles_preuves_vues.add(cle_pr)
            el = rangs_par_seg.get(det.segment.segment_id)
            preuves_montants.append(
                Preuve(
                    segment_id=det.segment.segment_id,
                    extrait=_extraire_fenetre_preuve(
                        det.segment.texte, det.debut, det.fin
                    ),
                    rang_dense=None,
                    rang_lexical=el.rang_lexical if el else None,
                    score_fusion=el.score_fusion if el else 0.0,
                )
            )

        # Valeur de reference : la plus frequente, ou la premiere apparue en cas d'egalite
        frequences: Counter[float] = Counter(d.valeur for d in detections_montants)
        valeur_ref: float = max(
            valeurs_ordonnees,
            key=lambda v: (frequences[v], -valeurs_ordonnees.index(v)),
        )
        detection_ref: DetectionMontant = next(
            d for d in detections_montants if d.valeur == valeur_ref
        )

        prop_ids_lies: list[str] = []
        for det_div in detections_montants:
            if det_div.valeur == valeur_ref:
                continue
            if det_div.segment.texte.count(det_div.extrait) != 1:
                continue
            remplacement_suggere: str = (
                detection_ref.extrait
                if det_div.avec_devise and detection_ref.avec_devise
                else detection_ref.texte_nombre
            )
            if remplacement_suggere == det_div.extrait:
                continue
            prop_id = _nouvelle_proposition_id()
            prop_ids_lies.append(prop_id)
            propositions.append(
                Proposition(
                    proposition_id=prop_id,
                    doc_id=doc_id,
                    version_base=version,
                    segment_id=det_div.segment.segment_id,
                    extrait_original=det_div.extrait,
                    position_extrait=PositionExtrait(debut=det_div.debut, fin=det_div.fin),
                    texte_propose=remplacement_suggere,
                    detail_structurel=None,
                    justification=(
                        f"Montant divergent detecte ({det_div.extrait} vs reference "
                        f"{detection_ref.extrait}) ; harmonisation soumise a revue humaine."
                    ),
                    categorie="coherence_chiffre",
                    gravite="majeure",
                    portee="textuelle",
                    preuves=list(preuves_montants),
                    niveau_confiance="moyenne",
                    agent_emetteur="coherence",
                    mode_traitement="heuristique",
                    drapeaux_revue=_drapeaux_texte(det_div.segment.texte),
                    etat="en_attente",
                    historique=[
                        EntreeHistorique(
                            etat="en_attente",
                            motif="emission_heuristique",
                            horodatage=maintenant,
                            acteur="agent",
                        )
                    ],
                )
            )

        resume_valeurs = ", ".join(formater_valeur_resume(v) for v in valeurs_ordonnees)
        constats.append(
            Constat(
                constat_id=f"cst_{uuid.uuid4().hex[:8]}",
                agent_emetteur="coherence",
                description=(
                    f"Plusieurs montants distincts apparaissent dans le document "
                    f"({resume_valeurs}). Verifier la coherence chiffree."
                ),
                preuves=preuves_montants,
                propositions_liees=prop_ids_lies,
            )
        )

    # 2. Verification de coherence des annees avec preuves centrees
    annees_trouvees: list[tuple[str, Segment, int, int]] = []
    for seg in segments:
        for m in MOTIF_ANNEE.finditer(seg.texte):
            annees_trouvees.append((m.group(1), seg, m.start(), m.end()))

    valeurs_annees = sorted({a for a, _, _, _ in annees_trouvees})
    if len(valeurs_annees) >= 2:
        resultats_dates = index_bm25.rechercher("date annee calendrier livraison", k=10)
        rangs_dates = {el.segment_id: el for el in resultats_dates}
        preuves_dates: list[Preuve] = []
        vus_dates: set[tuple[str, str]] = set()
        for annee, seg, deb_a, fin_a in annees_trouvees:
            cle_a = (seg.segment_id, annee)
            if cle_a in vus_dates:
                continue
            vus_dates.add(cle_a)
            el = rangs_dates.get(seg.segment_id)
            preuves_dates.append(
                Preuve(
                    segment_id=seg.segment_id,
                    extrait=_extraire_fenetre_preuve(seg.texte, deb_a, fin_a),
                    rang_dense=None,
                    rang_lexical=el.rang_lexical if el else None,
                    score_fusion=el.score_fusion if el else 0.0,
                )
            )
        constats.append(
            Constat(
                constat_id=f"cst_{uuid.uuid4().hex[:8]}",
                agent_emetteur="coherence",
                description=(
                    f"Plusieurs annees distinctes apparaissent dans le document "
                    f"({', '.join(valeurs_annees)}). Verifier la chronologie."
                ),
                preuves=preuves_dates,
                propositions_liees=[],
            )
        )

    return propositions, constats


def executer_agent_verificateur(
    propositions: list[Proposition],
    segments_par_id: dict[str, Segment],
    configuration: ConfigurationGlobale,
    annulation: threading.Event | None = None,
    constats: list[Constat] | None = None,
    rapport_verification: dict[str, Any] | None = None,
) -> list[Proposition]:
    """Controle l'ancrage, l'exactitude des preuves (propositions et constats) et le ratio d'edition."""
    maintenant: str = horodatage_utc()
    categories_ok = set(configuration.regles.categories_autorisees)

    for prop in propositions:
        if annulation is not None and annulation.is_set():
            break
        if prop.categorie not in categories_ok:
            prop.etat = "ecartee_par_verification"
            prop.historique.append(
                EntreeHistorique(
                    etat="ecartee_par_verification",
                    motif="ecartee_non_justifiee",
                    horodatage=maintenant,
                    acteur="verificateur",
                )
            )
            continue

        # INV-09 : chaque proposition doit presenter au moins une preuve valide
        if not prop.preuves:
            prop.etat = "ecartee_par_verification"
            if "preuve_manquante" not in prop.drapeaux_revue:
                prop.drapeaux_revue.append("preuve_manquante")
            prop.historique.append(
                EntreeHistorique(
                    etat="ecartee_par_verification",
                    motif="preuve_manquante",
                    horodatage=maintenant,
                    acteur="verificateur",
                )
            )
            _JOURNAL_VERIFICATEUR.warning(
                "Proposition %s ecartee : aucune preuve fournie.",
                prop.proposition_id,
            )
            continue

        # INV-09 : chaque preuve cite un segment existant ET un extrait exact de ce segment
        if any(not _preuve_est_valide(pr, segments_par_id) for pr in prop.preuves):
            prop.etat = "ecartee_par_verification"
            if "preuve_invalide" not in prop.drapeaux_revue:
                prop.drapeaux_revue.append("preuve_invalide")
            prop.historique.append(
                EntreeHistorique(
                    etat="ecartee_par_verification",
                    motif="preuve_invalide",
                    horodatage=maintenant,
                    acteur="verificateur",
                )
            )
            _JOURNAL_VERIFICATEUR.warning(
                "Proposition %s ecartee : preuve invalide (segment ou extrait non verifie).",
                prop.proposition_id,
            )
            continue

        if prop.portee == "textuelle":
            seg = segments_par_id.get(prop.segment_id or "")
            extrait = prop.extrait_original or ""
            if seg is None or not extrait or seg.texte.count(extrait) != 1:
                prop.etat = "ecartee_par_verification"
                prop.historique.append(
                    EntreeHistorique(
                        etat="ecartee_par_verification",
                        motif="extrait_introuvable_ou_ambigu",
                        horodatage=maintenant,
                        acteur="verificateur",
                    )
                )
                continue
            ratio = calculer_ratio_edition(extrait, prop.texte_propose)
            if ratio > configuration.pipeline.ratio_edition_alerte:
                if "ratio_edition_eleve" not in prop.drapeaux_revue:
                    prop.drapeaux_revue.append("ratio_edition_eleve")
        elif prop.portee == "structurelle" and prop.detail_structurel is None:
            prop.etat = "ecartee_par_verification"
            prop.historique.append(
                EntreeHistorique(
                    etat="ecartee_par_verification",
                    motif="ecartee_non_justifiee",
                    horodatage=maintenant,
                    acteur="verificateur",
                )
            )

    if constats is not None:
        constats_valides: list[Constat] = []
        constats_ecartes: list[dict[str, str]] = []
        constats_avertis: list[str] = []
        marqueur_avertissement = "[Avertissement verification : preuve(s) invalide(s) ecartee(s)]"
        for cst in constats:
            if annulation is not None and annulation.is_set():
                constats_valides.append(cst)
                continue
            if not cst.preuves:
                constats_ecartes.append(
                    {"constat_id": cst.constat_id, "motif": "preuve_manquante"}
                )
                _JOURNAL_VERIFICATEUR.warning(
                    "Constat %s ecarte : aucune preuve fournie.",
                    cst.constat_id,
                )
                continue
            preuves_ok = [
                pr for pr in cst.preuves if _preuve_est_valide(pr, segments_par_id)
            ]
            nb_invalides = len(cst.preuves) - len(preuves_ok)
            if nb_invalides > 0:
                if not preuves_ok:
                    constats_ecartes.append(
                        {"constat_id": cst.constat_id, "motif": "preuve_invalide"}
                    )
                    _JOURNAL_VERIFICATEUR.warning(
                        "Constat %s ecarte : %d preuve(s) invalide(s).",
                        cst.constat_id,
                        nb_invalides,
                    )
                    continue
                cst.preuves = preuves_ok
                if marqueur_avertissement not in cst.description:
                    cst.description = f"{cst.description} {marqueur_avertissement}"
                constats_avertis.append(cst.constat_id)
                _JOURNAL_VERIFICATEUR.warning(
                    "Constat %s conserve avec avertissement : %d preuve(s) invalide(s) ecartee(s).",
                    cst.constat_id,
                    nb_invalides,
                )
            constats_valides.append(cst)
        constats[:] = constats_valides
        if rapport_verification is not None:
            rapport_verification["constats_ecartes"] = constats_ecartes
            rapport_verification["constats_avertis"] = constats_avertis

    return propositions


def construire_contexte_verifie_synthese(
    propositions: list[Proposition],
    constats: list[Constat],
    segments_par_id: dict[str, Segment],
    rapport_verification: dict[str, Any] | None = None,
) -> ContexteVerifieSynthese:
    """Filtre et valide strictement les resultats amont avant transmission a la synthese."""
    props_verifiees: list[Proposition] = []
    for prop in propositions:
        if prop.etat == "ecartee_par_verification":
            continue
        if not prop.preuves or any(
            not _preuve_est_valide(pr, segments_par_id) for pr in prop.preuves
        ):
            continue
        props_verifiees.append(prop)

    constats_verifies: list[Constat] = []
    for cst in constats:
        if not cst.preuves or any(
            not _preuve_est_valide(pr, segments_par_id) for pr in cst.preuves
        ):
            continue
        constats_verifies.append(cst)

    preuves_verifiees: list[Preuve] = []
    cles_vues: set[tuple[str, str]] = set()
    for pr in [
        *[p_pr for prop in props_verifiees for p_pr in prop.preuves],
        *[c_pr for cst in constats_verifies for c_pr in cst.preuves],
    ]:
        cle = (pr.segment_id, pr.extrait)
        if cle not in cles_vues:
            cles_vues.add(cle)
            preuves_verifiees.append(pr)

    rapport = rapport_verification or {}
    constats_ecartes = tuple(
        dict(item)
        for item in (rapport.get("constats_ecartes") or [])
        if isinstance(item, dict)
    )
    constats_avertis = tuple(
        str(cid) for cid in (rapport.get("constats_avertis") or [])
    )
    return ContexteVerifieSynthese(
        propositions_verifiees=tuple(props_verifiees),
        constats_verifies=tuple(constats_verifies),
        propositions_ecartees=len(propositions) - len(props_verifiees),
        constats_ecartes=constats_ecartes,
        constats_avertis=constats_avertis,
        preuves_verifiees=tuple(preuves_verifiees),
    )


def executer_agent_synthese(
    document: Document | None,
    version_obj: Version | None,
    segments: list[Segment],
    contexte_verifie: ContexteVerifieSynthese,
    annulation: threading.Event | None = None,
    index_bm25: IndexBM25 | None = None,
) -> ResultatSynthese:
    """Produit une synthese extractive deterministe a partir des seuls resultats verifies."""
    if annulation is not None and annulation.is_set():
        return ResultatSynthese(synthese="", mode_traitement="heuristique")

    titre = document.titre if (document and document.titre) else "Document sans titre"
    sections = [
        noeud.titre for noeud in (version_obj.hierarchie if version_obj else [])
    ]
    parties: list[str] = [
        f"Synthese extractive (mode heuristique) — {titre} ({len(segments)} segment(s))."
    ]
    if sections:
        apercu_plan = ", ".join(sections[:6])
        if len(sections) > 6:
            apercu_plan += ", ..."
        parties.append(f"Structure identifiee : {apercu_plan}.")

    segments_selectionnes: list[Segment] = []
    rangs_bm25: dict[str, ElementRecherche] = {}
    if index_bm25 is not None and segments:
        segments_par_id = {s.segment_id: s for s in segments}
        requetes = [
            "objectif conclusion resume budget date resultat decision projet",
            *[c.description for c in contexte_verifie.constats_verifies[:3]],
        ]
        for req in requetes:
            if annulation is not None and annulation.is_set():
                return ResultatSynthese(synthese="", mode_traitement="heuristique")
            if not req.strip():
                continue
            for el in index_bm25.rechercher(req, k=5):
                if el.segment_id not in rangs_bm25:
                    rangs_bm25[el.segment_id] = el
                seg_cible = segments_par_id.get(el.segment_id)
                if seg_cible is not None and seg_cible not in segments_selectionnes:
                    segments_selectionnes.append(seg_cible)
                if len(segments_selectionnes) >= 3:
                    break
            if len(segments_selectionnes) >= 3:
                break

    for seg in segments:
        if len(segments_selectionnes) >= 3:
            break
        if seg not in segments_selectionnes:
            segments_selectionnes.append(seg)

    extraits_cles: list[str] = []
    preuves_utilisees: list[Preuve] = list(contexte_verifie.preuves_verifiees)
    cles_preuves: set[tuple[str, str]] = {
        (pr.segment_id, pr.extrait) for pr in preuves_utilisees
    }
    for seg in segments_selectionnes:
        premiere_ligne = " ".join(seg.texte.strip().split())
        if not premiere_ligne:
            continue
        if len(premiere_ligne) > 160:
            premiere_ligne = premiere_ligne[:157].rstrip() + "..."
        extraits_cles.append(premiere_ligne)
        pr_seg = _construire_preuve_segment(
            seg, 0, min(len(seg.texte), 180), rangs_bm25
        )
        cle_pr = (pr_seg.segment_id, pr_seg.extrait)
        if cle_pr not in cles_preuves:
            cles_preuves.add(cle_pr)
            preuves_utilisees.append(pr_seg)
    if extraits_cles:
        parties.append("Apercu du contenu : " + " ".join(extraits_cles))

    nb_constats = len(contexte_verifie.constats_verifies)
    nb_props = len(contexte_verifie.propositions_verifiees)
    nb_preuves = len(contexte_verifie.preuves_verifiees)
    bilan = (
        f"Bilan verifie : {nb_constats} constat(s) et {nb_props} proposition(s) "
        f"appuyes sur {nb_preuves} preuve(s) verifiee(s)."
    )
    if contexte_verifie.propositions_ecartees or contexte_verifie.constats_ecartes:
        bilan += (
            f" Elements ecartes par le verificateur : "
            f"{contexte_verifie.propositions_ecartees} proposition(s), "
            f"{len(contexte_verifie.constats_ecartes)} constat(s)."
        )
    parties.append(bilan)
    return ResultatSynthese(
        synthese="\n".join(parties),
        mode_traitement="heuristique",
        preuves_utilisees=tuple(preuves_utilisees),
    )

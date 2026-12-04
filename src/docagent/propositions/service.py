"""Gestion deterministe des conflits, transitions, diff et application selective."""

import asyncio
import difflib
from typing import Any
import unicodedata
import uuid

from docagent.ingestion.lecteur import (
    calculer_hash,
    extraire_hierarchie,
    normaliser_avec_correspondance,
)
from docagent.metriques.similarite import calculer_ratio_edition
from docagent.noyau.configuration import ConfigurationGlobale
from docagent.noyau.erreurs import ErreurDocAgent
from docagent.noyau.schemas import (
    BlocDiff,
    Diff,
    EntreeHistorique,
    GroupeConflit,
    Proposition,
    RapportPropositionApplication,
    RecommandationConflit,
    RequeteApplication,
    ResultatApplication,
    Segment,
    Version,
    horodatage_utc,
)
from docagent.segmentation.segmenteur import segmenter_version
from docagent.stockage.memoire import DepotMemoire

__all__ = [
    "appliquer_decision",
    "calculer_cle_deduplication",
    "calculer_diff",
    "calculer_ratio_edition",
    "dedupliquer_propositions",
    "detecter_groupes_conflit",
    "simuler_ou_appliquer",
]


def calculer_cle_deduplication(proposition: Proposition) -> tuple[Any, ...]:
    """Construit une cle deterministe a partir des caracteristiques pertinentes."""
    if proposition.portee == "textuelle":
        pos_debut: int | None = (
            proposition.position_extrait.debut
            if proposition.position_extrait is not None
            else None
        )
        pos_fin: int | None = (
            proposition.position_extrait.fin
            if proposition.position_extrait is not None
            else None
        )
        return (
            proposition.doc_id,
            proposition.version_base,
            proposition.agent_emetteur,
            "textuelle",
            proposition.categorie,
            proposition.segment_id,
            proposition.extrait_original,
            pos_debut,
            pos_fin,
            proposition.texte_propose,
        )

    detail = proposition.detail_structurel
    return (
        proposition.doc_id,
        proposition.version_base,
        proposition.agent_emetteur,
        "structurelle",
        proposition.categorie,
        proposition.segment_id,
        detail.operation if detail is not None else None,
        tuple(detail.segments_cibles) if detail is not None else (),
        (
            tuple(detail.chemin_section_cible)
            if (detail is not None and detail.chemin_section_cible is not None)
            else None
        ),
        detail.apercu_structure if detail is not None else None,
        proposition.texte_propose,
    )


def dedupliquer_propositions(
    nouvelles: list[Proposition],
    existantes: list[Proposition] | None = None,
) -> tuple[list[Proposition], dict[str, str]]:
    """Filtre de facon deterministe les doublons exacts en preservant l'existant."""
    par_cle: dict[tuple[Any, ...], Proposition] = {}
    for prop_ex in existantes or []:
        cle_ex = calculer_cle_deduplication(prop_ex)
        if cle_ex not in par_cle:
            par_cle[cle_ex] = prop_ex

    retenues: list[Proposition] = []
    remappage_ids: dict[str, str] = {}
    for prop in nouvelles:
        cle = calculer_cle_deduplication(prop)
        deja_connue = par_cle.get(cle)
        if deja_connue is not None:
            if not deja_connue.preuves and prop.preuves:
                deja_connue.preuves = list(prop.preuves)
            remappage_ids[prop.proposition_id] = deja_connue.proposition_id
        else:
            par_cle[cle] = prop
            retenues.append(prop)
            remappage_ids[prop.proposition_id] = prop.proposition_id

    return retenues, remappage_ids


def _plages_se_chevauchent(p1: Proposition, p2: Proposition) -> bool:
    """Indique si deux propositions textuelles sur le meme segment se recoupent."""
    if p1.portee != "textuelle" or p2.portee != "textuelle":
        return False
    if p1.segment_id is None or p1.segment_id != p2.segment_id:
        return False
    if p1.position_extrait is not None and p2.position_extrait is not None:
        return not (
            p1.position_extrait.fin <= p2.position_extrait.debut
            or p2.position_extrait.fin <= p1.position_extrait.debut
        )
    if p1.extrait_original and p2.extrait_original:
        return (
            p1.extrait_original in p2.extrait_original
            or p2.extrait_original in p1.extrait_original
        )
    return False


def _segments_vises_structurels(prop: Proposition) -> set[str]:
    """Retourne l'ensemble des identifiants de segments vises par une proposition structurelle."""
    cibles: set[str] = set()
    if prop.detail_structurel is not None:
        cibles.update(prop.detail_structurel.segments_cibles)
    if prop.segment_id:
        cibles.add(prop.segment_id)
    return cibles


def _est_conflit_structurel(p1: Proposition, p2: Proposition) -> bool:
    """Indique si au moins une proposition structurelle recouvre la cible de l'autre."""
    if p1.portee == "structurelle" and p2.portee == "structurelle":
        c1 = _segments_vises_structurels(p1)
        c2 = _segments_vises_structurels(p2)
        if c1 & c2:
            return True
        if (
            not c1
            and not c2
            and p1.detail_structurel is not None
            and p2.detail_structurel is not None
            and p1.detail_structurel.chemin_section_cible
            and p1.detail_structurel.chemin_section_cible
            == p2.detail_structurel.chemin_section_cible
        ):
            return True
        return False

    if p1.portee == "structurelle":
        return bool(p2.segment_id and p2.segment_id in _segments_vises_structurels(p1))
    if p2.portee == "structurelle":
        return bool(p1.segment_id and p1.segment_id in _segments_vises_structurels(p2))
    return False


def _classer_conflit_paire(p1: Proposition, p2: Proposition) -> str | None:
    """Determine le type de conflit direct entre deux propositions (ou None)."""
    if (
        p1.portee == "textuelle"
        and p2.portee == "textuelle"
        and p1.segment_id is not None
        and p1.segment_id == p2.segment_id
        and p1.extrait_original == p2.extrait_original
        and p1.texte_propose == p2.texte_propose
        and (
            p1.position_extrait is None
            or p2.position_extrait is None
            or (
                p1.position_extrait.debut == p2.position_extrait.debut
                and p1.position_extrait.fin == p2.position_extrait.fin
            )
        )
    ):
        return "doublon"
    if _plages_se_chevauchent(p1, p2):
        return "recouvrement_textuel"
    if _est_conflit_structurel(p1, p2):
        return "conflit_structurel"
    return None


def detecter_groupes_conflit(propositions: list[Proposition]) -> list[GroupeConflit]:
    """Regroupe transitivement les propositions en conflit sans en supprimer (INV-06)."""
    n: int = len(propositions)
    if n < 2:
        return []

    parents: list[int] = list(range(n))
    types_aretes_par_racine: dict[int, set[str]] = {}

    def _trouver_racine(x: int) -> int:
        """Trouve le representant de la composante connexe avec compression de chemin."""
        while parents[x] != x:
            parents[x] = parents[parents[x]]
            x = parents[x]
        return x

    aretes: list[tuple[int, int, str]] = []
    for i in range(n):
        for j in range(i + 1, n):
            type_c = _classer_conflit_paire(propositions[i], propositions[j])
            if type_c is not None:
                aretes.append((i, j, type_c))
                ri, rj = _trouver_racine(i), _trouver_racine(j)
                if ri != rj:
                    if ri < rj:
                        parents[rj] = ri
                    else:
                        parents[ri] = rj

    if not aretes:
        return []

    for i, _, type_c in aretes:
        racine = _trouver_racine(i)
        types_aretes_par_racine.setdefault(racine, set()).add(type_c)

    composantes: dict[int, list[Proposition]] = {}
    for idx, prop in enumerate(propositions):
        racine = _trouver_racine(idx)
        composantes.setdefault(racine, []).append(prop)

    groupes: list[GroupeConflit] = []
    for racine in sorted(composantes.keys()):
        membres = composantes[racine]
        if len(membres) < 2:
            continue
        types_presents = types_aretes_par_racine.get(racine, {"recouvrement_textuel"})
        if "conflit_structurel" in types_presents:
            type_groupe = "conflit_structurel"
        elif "recouvrement_textuel" in types_presents:
            type_groupe = "recouvrement_textuel"
        else:
            type_groupe = "doublon"

        groupe_id: str = f"grp_{uuid.uuid4().hex[:8]}"
        ids: list[str] = []
        for m in membres:
            m.groupe_conflit = groupe_id
            ids.append(m.proposition_id)
        option_fav = next(
            (m.proposition_id for m in membres if m.portee == "textuelle"),
            ids[0],
        )
        groupes.append(
            GroupeConflit(
                groupe_id=groupe_id,
                type=type_groupe,  # type: ignore[arg-type]
                propositions=ids,
                recommandation=RecommandationConflit(
                    option_privilegiee=option_fav,
                    ordre_suggere=ids,
                    motif="Recommandation indicative du Verificateur ; la decision reste humaine.",
                ),
            )
        )
    return groupes


def appliquer_decision(
    proposition: Proposition,
    decision: str,
    commentaire: str | None = None,
) -> Proposition:
    """Applique une transition humaine conforme a DEC-118 sans modifier le document."""
    maintenant: str = horodatage_utc()
    motif: str = "decision_utilisateur"
    if commentaire:
        motif = f"decision_utilisateur: {commentaire[:120]}"

    if decision == "accepter":
        if proposition.etat != "en_attente":
            raise ErreurDocAgent(
                "ETAT_INVALIDE",
                409,
                "Seule une proposition en_attente peut etre acceptee.",
            )
        proposition.etat = "acceptee"
    elif decision == "refuser":
        if proposition.etat != "en_attente":
            raise ErreurDocAgent(
                "ETAT_INVALIDE",
                409,
                "Seule une proposition en_attente peut etre refusee.",
            )
        proposition.etat = "refusee"
    elif decision == "remettre_en_attente":
        # DEC-118 : autorise uniquement depuis acceptee -> en_attente
        if proposition.etat != "acceptee":
            raise ErreurDocAgent(
                "ETAT_INVALIDE",
                409,
                "remettre_en_attente est autorisee uniquement depuis l'etat acceptee.",
            )
        proposition.etat = "en_attente"
    else:
        raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Decision inconnue.")

    proposition.historique.append(
        EntreeHistorique(
            etat=proposition.etat,
            motif=motif,
            horodatage=maintenant,
            acteur="utilisateur",
        )
    )
    return proposition


def calculer_diff(
    version_source: int,
    version_cible: int | None,
    texte_avant: str,
    texte_apres: str,
) -> Diff:
    """Produit un diff lisible par blocs via difflib (DEC-109)."""
    lignes_avant: list[str] = texte_avant.splitlines()
    lignes_apres: list[str] = texte_apres.splitlines()
    comparateur = difflib.SequenceMatcher(None, lignes_avant, lignes_apres)
    blocs: list[BlocDiff] = []
    correspondance_type = {
        "equal": "egal",
        "insert": "ajout",
        "delete": "suppression",
        "replace": "remplacement",
    }
    for tag, i1, i2, j1, j2 in comparateur.get_opcodes():
        blocs.append(
            BlocDiff(
                type=correspondance_type[tag],  # type: ignore[arg-type]
                segment_id=None,
                avant="\n".join(lignes_avant[i1:i2]),
                apres="\n".join(lignes_apres[j1:j2]),
            )
        )
    return Diff(version_source=version_source, version_cible=version_cible, blocs=blocs)


def _resoudre_plage_source(
    segment: Segment,
    correspondance: list[int] | None,
    extrait: str,
    texte_source_doc: str,
) -> tuple[int, int] | None:
    """Resout la plage exacte dans le texte source original sans ambiguite (M-03, INV-20)."""
    if correspondance is None or not extrait:
        return None
    if segment.texte.count(extrait) != 1:
        return None
    debut_norm: int = segment.texte.find(extrait)
    if debut_norm < 0:
        return None
    fin_norm: int = debut_norm + len(extrait)
    if fin_norm >= len(correspondance):
        return None
    debut_rel_src: int = correspondance[debut_norm]
    fin_rel_src: int = correspondance[fin_norm]
    debut_abs: int = segment.position_source.debut + debut_rel_src
    fin_abs: int = segment.position_source.debut + fin_rel_src
    if debut_abs < 0 or fin_abs > len(texte_source_doc) or debut_abs >= fin_abs:
        return None

    # Refuse toute coupure au milieu d'une sequence de diacritiques combinants
    if debut_abs > 0 and unicodedata.combining(texte_source_doc[debut_abs]) != 0:
        return None
    if fin_abs < len(texte_source_doc) and unicodedata.combining(texte_source_doc[fin_abs]) != 0:
        return None

    tranche_norm, _, _ = normaliser_avec_correspondance(texte_source_doc[debut_abs:fin_abs])
    if tranche_norm != extrait:
        return None
    return debut_abs, fin_abs


def _chevauche_une_proposition_appliquee(
    prop: Proposition,
    propositions_appliquees: list[Proposition],
) -> bool:
    """Determine si une proposition textuelle chevauche directement une proposition appliquee."""
    if prop.portee != "textuelle":
        return False
    for p_app in propositions_appliquees:
        if _classer_conflit_paire(prop, p_app) in ("doublon", "recouvrement_textuel"):
            return True
    return False


def _reevaluer_propositions_actives(
    depot: DepotMemoire,
    doc_id: str,
    nouvelle_version: int,
    est_structurelle: bool,
    nouveau_texte_source: str,
    nouveaux_segments: dict[str, Segment],
    propositions_appliquees: list[Proposition],
) -> None:
    """Reevalue toutes les propositions actives (en_attente et acceptee, DEC-108, DEC-118)."""
    maintenant: str = horodatage_utc()
    propositions_appliquees_ids = {p.proposition_id for p in propositions_appliquees}
    anciens_segments = {
        s.segment_id: s
        for s in depot.segments.get((doc_id, nouvelle_version - 1), [])
    }

    for prop_id in depot.propositions_par_doc.get(doc_id, []):
        prop = depot.propositions[prop_id]
        if prop_id in propositions_appliquees_ids:
            continue
        if prop.etat not in ("en_attente", "acceptee"):
            continue

        # 1. Version structurelle : toutes les propositions actives deviennent obsoletes (DEC-108)
        if est_structurelle:
            prop.etat = "obsolete"
            prop.historique.append(
                EntreeHistorique(
                    etat="obsolete",
                    motif="restructuration",
                    horodatage=maintenant,
                    acteur="systeme",
                )
            )
            continue

        # 2. Chevauchement direct avec une modification textuelle effectivement appliquee
        if _chevauche_une_proposition_appliquee(prop, propositions_appliquees):
            prop.etat = "obsolete"
            prop.historique.append(
                EntreeHistorique(
                    etat="obsolete",
                    motif="chevauche_proposition_appliquee",
                    horodatage=maintenant,
                    acteur="systeme",
                )
            )
            continue

        # 3. Proposition structurelle consultative : verifie l'integrite de ses segments cibles
        if prop.portee == "structurelle":
            cibles_struct = _segments_vises_structurels(prop)
            if any(cid not in nouveaux_segments for cid in cibles_struct):
                prop.etat = "obsolete"
                prop.historique.append(
                    EntreeHistorique(
                        etat="obsolete",
                        motif="segment_introuvable",
                        horodatage=maintenant,
                        acteur="systeme",
                    )
                )
            elif any(
                anciens_segments.get(cid) is None
                or anciens_segments[cid].hash_contenu != nouveaux_segments[cid].hash_contenu
                for cid in cibles_struct
            ):
                prop.etat = "obsolete"
                prop.historique.append(
                    EntreeHistorique(
                        etat="obsolete",
                        motif="segment_modifie",
                        horodatage=maintenant,
                        acteur="systeme",
                    )
                )
            else:
                prop.version_base = nouvelle_version
            continue

        # 4. Proposition textuelle : exige segment present, hash inchange, extrait unique et correspondance sure
        seg_nouveau = nouveaux_segments.get(prop.segment_id or "")
        if seg_nouveau is None:
            prop.etat = "obsolete"
            prop.historique.append(
                EntreeHistorique(
                    etat="obsolete",
                    motif="segment_introuvable",
                    horodatage=maintenant,
                    acteur="systeme",
                )
            )
            continue

        seg_ancien = anciens_segments.get(prop.segment_id or "")
        if seg_ancien is None or seg_ancien.hash_contenu != seg_nouveau.hash_contenu:
            prop.etat = "obsolete"
            prop.historique.append(
                EntreeHistorique(
                    etat="obsolete",
                    motif="segment_modifie",
                    horodatage=maintenant,
                    acteur="systeme",
                )
            )
            continue

        extrait = prop.extrait_original or ""
        occurrences: int = seg_nouveau.texte.count(extrait) if extrait else 0
        if occurrences != 1:
            prop.etat = "obsolete"
            prop.historique.append(
                EntreeHistorique(
                    etat="obsolete",
                    motif="extrait_introuvable_ou_ambigu",
                    horodatage=maintenant,
                    acteur="systeme",
                )
            )
            continue

        corr_nouvelle = depot.correspondances_positions.get(
            (doc_id, nouvelle_version, seg_nouveau.segment_id)
        )
        plage_verifiee = _resoudre_plage_source(
            seg_nouveau, corr_nouvelle, extrait, nouveau_texte_source
        )
        if plage_verifiee is None:
            prop.etat = "obsolete"
            prop.historique.append(
                EntreeHistorique(
                    etat="obsolete",
                    motif="correspondance_incertaine",
                    horodatage=maintenant,
                    acteur="systeme",
                )
            )
            continue

        prop.version_base = nouvelle_version


async def simuler_ou_appliquer(
    depot: DepotMemoire,
    doc_id: str,
    requete: RequeteApplication,
    configuration: ConfigurationGlobale,
) -> ResultatApplication:
    """Verifie, simule ou applique atomiquement des propositions acceptees (M-13)."""
    if doc_id not in depot.documents:
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")
    if len(set(requete.propositions)) != len(requete.propositions):
        raise ErreurDocAgent(
            "REQUETE_INVALIDE",
            400,
            "La liste des propositions ne doit pas contenir d'identifiants en double.",
        )

    async with depot.obtenir_verrou(doc_id):
        document = depot.documents[doc_id]
        if requete.version_attendue != document.version_courante:
            raise ErreurDocAgent(
                "VERSION_OBSOLETE",
                409,
                "La version attendue ne correspond plus a la version courante.",
            )

        version_courante_obj = depot.versions[doc_id][document.version_courante]
        texte_source: str = version_courante_obj.contenu or ""
        anciens_segs_liste: list[Segment] = depot.segments.get(
            (doc_id, document.version_courante), []
        )
        segments_par_id: dict[str, Segment] = {s.segment_id: s for s in anciens_segs_liste}

        propositions_cibles: list[Proposition] = []
        for prop_id in requete.propositions:
            prop = depot.propositions.get(prop_id)
            if prop is None or prop.doc_id != doc_id:
                raise ErreurDocAgent(
                    "RESSOURCE_INTROUVABLE",
                    404,
                    "Proposition introuvable pour ce document.",
                )
            propositions_cibles.append(prop)

        rapport: list[RapportPropositionApplication] = []
        editions_source: list[tuple[int, int, str, Proposition]] = []
        plages_retenues: list[tuple[int, int]] = []

        for prop in propositions_cibles:
            codes: list[str] = []
            if prop.portee == "structurelle":
                codes.append("PORTEE_NON_APPLICABLE")
            if prop.etat != "acceptee":
                codes.append("NON_ACCEPTEE")
            if prop.version_base != document.version_courante:
                codes.append("VERSION_BASE_DIFFERENTE")

            plage: tuple[int, int] | None = None
            if prop.portee == "textuelle" and prop.segment_id:
                seg = segments_par_id.get(prop.segment_id)
                if seg is None:
                    codes.append("CIBLE_OBSOLETE")
                else:
                    extrait = prop.extrait_original or ""
                    nb_occ = seg.texte.count(extrait) if extrait else 0
                    if nb_occ == 0:
                        codes.append("EXTRAIT_INTROUVABLE")
                    elif nb_occ > 1:
                        codes.append("CIBLE_AMBIGUE")
                    else:
                        corr = depot.correspondances_positions.get(
                            (doc_id, document.version_courante, seg.segment_id)
                        )
                        plage = _resoudre_plage_source(seg, corr, extrait, texte_source)
                        if plage is None:
                            codes.append("CORRESPONDANCE_INCERTAINE")
                        elif len(codes) == 0:
                            # Seules les propositions reellement applicables reservent une plage
                            for d_ex, f_ex in plages_retenues:
                                if not (plage[1] <= d_ex or f_ex <= plage[0]):
                                    codes.append("CHEVAUCHEMENT")
                                    break
                            if "CHEVAUCHEMENT" not in codes:
                                plages_retenues.append(plage)
            elif prop.portee == "textuelle" and not prop.segment_id:
                codes.append("CIBLE_OBSOLETE")

            applicable_prop: bool = len(codes) == 0
            rapport.append(
                RapportPropositionApplication(
                    proposition_id=prop.proposition_id,
                    applicable=applicable_prop,
                    codes_refus=codes,
                )
            )
            if applicable_prop and plage is not None:
                editions_source.append((plage[0], plage[1], prop.texte_propose, prop))

        tout_applicable: bool = all(r.applicable for r in rapport)
        if not tout_applicable:
            if requete.simulation:
                return ResultatApplication(
                    simulation=True,
                    applicable=False,
                    rapport=rapport,
                    diff=None,
                    nouvelle_version=None,
                )
            raise ErreurDocAgent(
                "APPLICATION_REFUSEE",
                409,
                "Au moins une proposition n'est pas applicable.",
                details=[r.model_dump() for r in rapport],
            )

        # Construction du nouveau texte en appliquant de la fin vers le debut
        nouveau_texte: str = texte_source
        for debut_abs, fin_abs, remplacement, _ in sorted(
            editions_source, key=lambda item: item[0], reverse=True
        ):
            nouveau_texte = nouveau_texte[:debut_abs] + remplacement + nouveau_texte[fin_abs:]

        if requete.simulation:
            diff_simu = await asyncio.to_thread(
                calculer_diff,
                document.version_courante,
                None,
                texte_source,
                nouveau_texte,
            )
            return ResultatApplication(
                simulation=True,
                applicable=True,
                rapport=rapport,
                diff=diff_simu,
                nouvelle_version=None,
            )

        # Application reelle : creation d'une nouvelle version immuable (DEC-108)
        nouveau_num: int = document.version_courante + 1
        maintenant: str = horodatage_utc()
        _, hierarchie = await asyncio.to_thread(extraire_hierarchie, nouveau_texte)
        nouveaux_segs, nouvelles_corrs = await asyncio.to_thread(
            segmenter_version, doc_id, nouveau_num, nouveau_texte, configuration
        )
        est_structurelle: bool = (
            [s.segment_id for s in anciens_segs_liste]
            != [s.segment_id for s in nouveaux_segs]
        ) or (version_courante_obj.hierarchie != hierarchie)

        nouvelle_version_obj = Version(
            doc_id=doc_id,
            version=nouveau_num,
            cree_le=maintenant,
            hash=calculer_hash(nouveau_texte),
            est_structurelle=est_structurelle,
            hierarchie=hierarchie,
            contenu=nouveau_texte,
        )
        depot.versions[doc_id][nouveau_num] = nouvelle_version_obj
        depot.segments[(doc_id, nouveau_num)] = nouveaux_segs
        for seg_id, corr in nouvelles_corrs.items():
            depot.correspondances_positions[(doc_id, nouveau_num, seg_id)] = corr
        document.version_courante = nouveau_num

        propositions_appliquees: list[Proposition] = []
        for _, _, _, prop in editions_source:
            prop.etat = "appliquee"
            prop.historique.append(
                EntreeHistorique(
                    etat="appliquee",
                    motif="application_validee",
                    horodatage=maintenant,
                    acteur="utilisateur",
                )
            )
            propositions_appliquees.append(prop)

        _reevaluer_propositions_actives(
            depot=depot,
            doc_id=doc_id,
            nouvelle_version=nouveau_num,
            est_structurelle=est_structurelle,
            nouveau_texte_source=nouveau_texte,
            nouveaux_segments={s.segment_id: s for s in nouveaux_segs},
            propositions_appliquees=propositions_appliquees,
        )

        diff_reel = await asyncio.to_thread(
            calculer_diff,
            nouveau_num - 1,
            nouveau_num,
            texte_source,
            nouveau_texte,
        )
        return ResultatApplication(
            simulation=False,
            applicable=True,
            rapport=rapport,
            diff=diff_reel,
            nouvelle_version=nouveau_num,
        )

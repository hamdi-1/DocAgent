"""Orchestration complete : import, indexation DEC-117, graphe d'agents et recherche."""

import asyncio
from collections.abc import Callable
from graphlib import TopologicalSorter
import inspect
import logging
import threading
import time
from typing import Any
import uuid

from docagent.agents.heuristiques import (
    ContexteVerifieSynthese,
    ResultatSynthese,
    construire_contexte_verifie_synthese,
    executer_agent_coherence,
    executer_agent_editeur,
    executer_agent_structurer,
    executer_agent_synthese,
    executer_agent_verificateur,
)
from docagent.ingestion.lecteur import ingerer_document
from docagent.noyau.configuration import ConfigurationGlobale
from docagent.noyau.erreurs import ErreurDocAgent
from docagent.noyau.journalisation import creer_journal
from docagent.noyau.schemas import (
    Analyse,
    Constat,
    Document,
    GroupeConflit,
    Proposition,
    ResultatAgent,
    RequeteAnalyse,
    RequeteRecherche,
    ResultatRecherche,
    Segment,
    TacheAnalyse,
    Version,
    horodatage_utc,
)
from docagent.propositions.service import dedupliquer_propositions, detecter_groupes_conflit
from docagent.recherche.bm25 import IndexBM25
from docagent.segmentation.segmenteur import segmenter_version
from docagent.stockage.memoire import ControleAnnulationAnalyse, DepotMemoire

AGENTS_DISPONIBLES: frozenset[str] = frozenset(
    {"structurer", "editeur", "coherence", "verificateur", "synthese"}
)
_JOURNAL_ORCHESTRATION: logging.Logger = creer_journal("docagent.orchestration")[0]


def _appeler_agent_sync(
    fonction: Callable[..., Any],
    *args: Any,
    annulation: threading.Event,
    **options: Any,
) -> Any:
    """Appelle une fonction d'agent en lui passant les options nommees qu'elle accepte."""
    try:
        parametres = inspect.signature(fonction).parameters
        accepte_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in parametres.values()
        )
    except (TypeError, ValueError):
        parametres = {}
        accepte_var_kw = False
    toutes_options: dict[str, Any] = {"annulation": annulation, **options}
    kwargs_filtres: dict[str, Any] = {
        cle: valeur
        for cle, valeur in toutes_options.items()
        if accepte_var_kw
        or (
            cle in parametres
            and parametres[cle].kind != inspect.Parameter.POSITIONAL_ONLY
        )
    }
    return fonction(*args, **kwargs_filtres)


def _consommer_exception_tache(tache: asyncio.Task[Any]) -> None:
    """Evite les avertissements asyncio sur une tache abandonnee apres timeout/annulation."""
    if not tache.cancelled():
        _ = tache.exception()


def _actualiser_groupes_conflit_version(
    depot: DepotMemoire,
    doc_id: str,
    version: int,
) -> None:
    """Recalcule de facon idempotente les groupes de conflit d'une version."""
    props_doc = [
        depot.propositions[pid] for pid in depot.propositions_par_doc.get(doc_id, [])
    ]
    props_version = [p for p in props_doc if p.version_base == version]
    ids_version = {p.proposition_id for p in props_version}

    groupes_existants = depot.groupes_conflit.get(doc_id, [])
    groupes_autres_versions: list[GroupeConflit] = []
    anciens_ids_par_membres: dict[tuple[frozenset[str], str], str] = {}

    for grp in groupes_existants:
        if any(pid in ids_version for pid in grp.propositions):
            anciens_ids_par_membres[(frozenset(grp.propositions), grp.type)] = grp.groupe_id
        else:
            groupes_autres_versions.append(grp)

    for prop in props_version:
        prop.groupe_conflit = None

    nouveaux_groupes = detecter_groupes_conflit(props_version)
    map_props_version = {p.proposition_id: p for p in props_version}
    for grp in nouveaux_groupes:
        cle_grp = (frozenset(grp.propositions), grp.type)
        ancien_id = anciens_ids_par_membres.get(cle_grp)
        if ancien_id is not None:
            grp.groupe_id = ancien_id
            for pid in grp.propositions:
                if pid in map_props_version:
                    map_props_version[pid].groupe_conflit = ancien_id

    depot.groupes_conflit[doc_id] = groupes_autres_versions + nouveaux_groupes


def _executer_noeud_synthese(
    fonction: Callable[..., Any],
    document: Document | None,
    version_obj: Version | None,
    segments: list[Segment],
    contexte_verifie: ContexteVerifieSynthese,
    annulation: threading.Event,
    index_bm25: IndexBM25 | None = None,
) -> ResultatSynthese:
    """Execute l'agent synthese sur le seul contexte verifie avec repli fournisseur."""
    try:
        parametres = inspect.signature(fonction).parameters
        premier_param = next(iter(parametres), "")
    except (TypeError, ValueError):
        parametres = {}
        premier_param = ""

    utiliser_signature_dag = (
        fonction is executer_agent_synthese
        or premier_param == "document"
        or "document" in parametres
    )
    try:
        if utiliser_signature_dag:
            brut = _appeler_agent_sync(
                fonction,
                document,
                version_obj,
                segments,
                contexte_verifie,
                annulation=annulation,
                index_bm25=index_bm25,
            )
        else:
            brut = _appeler_agent_sync(
                fonction,
                segments,
                list(contexte_verifie.constats_verifies),
                annulation=annulation,
                index_bm25=index_bm25,
                contexte_verifie=contexte_verifie,
            )
    except Exception as exc:
        if type(exc).__name__ == "ErreurFournisseurGemini" and hasattr(exc, "code"):
            _JOURNAL_ORCHESTRATION.warning(
                "Repli synthese vers heuristique (code=%s)",
                getattr(exc, "code", "FOURNISSEUR_INDISPONIBLE"),
            )
            repli = executer_agent_synthese(
                document,
                version_obj,
                segments,
                contexte_verifie,
                annulation=annulation,
                index_bm25=index_bm25,
            )
            return ResultatSynthese(
                synthese=repli.synthese,
                mode_traitement="heuristique",
                preuves_utilisees=repli.preuves_utilisees,
                code_degradation=str(getattr(exc, "code")),
            )
        raise

    if isinstance(brut, ResultatSynthese):
        return brut
    if isinstance(brut, str) and brut.strip():
        est_gemini = (
            getattr(fonction, "__self__", None).__class__.__name__ == "AdaptateurGemini"
        )
        return ResultatSynthese(
            synthese=brut.strip(),
            mode_traitement="complet" if est_gemini else "heuristique",
            preuves_utilisees=contexte_verifie.preuves_verifiees,
        )
    repli_vide = executer_agent_synthese(
        document,
        version_obj,
        segments,
        contexte_verifie,
        annulation=annulation,
        index_bm25=index_bm25,
    )
    return ResultatSynthese(
        synthese=repli_vide.synthese,
        mode_traitement="heuristique",
        preuves_utilisees=repli_vide.preuves_utilisees,
        code_degradation="SYNTHESE_VIDE_REPLI_HEURISTIQUE",
    )


def importer_document(
    depot: DepotMemoire,
    nom_fichier: str,
    contenu_octets: bytes,
    configuration: ConfigurationGlobale,
    proprietaire_id: str = "local",
) -> Document:
    """Orchestre ingestion et segmentation sans indexation (DEC-117)."""
    document, version_1, texte_source = ingerer_document(
        nom_fichier=nom_fichier,
        contenu_octets=contenu_octets,
        configuration=configuration,
    )
    segments, correspondances = segmenter_version(
        doc_id=document.doc_id,
        version=1,
        texte_source=texte_source,
        configuration=configuration,
    )
    depot.documents[document.doc_id] = document
    depot.proprietaires_documents[document.doc_id] = proprietaire_id
    depot.versions[document.doc_id] = {1: version_1}
    depot.segments[(document.doc_id, 1)] = segments
    for seg_id, corr in correspondances.items():
        depot.correspondances_positions[(document.doc_id, 1, seg_id)] = corr
    depot.propositions_par_doc[document.doc_id] = []
    depot.groupes_conflit[document.doc_id] = []
    depot.analyses_par_doc[document.doc_id] = []
    return document


def supprimer_document_orchestre(depot: DepotMemoire, doc_id: str) -> None:
    """Annule toute analyse active puis supprime les donnees du document en memoire."""
    if doc_id not in depot.documents:
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")
    for analyse_id in depot.analyses_par_doc.get(doc_id, []):
        ctrl = depot.controles_analyses.get(analyse_id)
        if ctrl is not None:
            ctrl.declencher()
        analyse = depot.analyses.get(analyse_id)
        if analyse and analyse.etat in ("en_attente", "en_cours"):
            analyse.etat = "annulee"
            analyse.fin = horodatage_utc()
    depot.supprimer_document(doc_id)


async def lancer_analyse(
    depot: DepotMemoire,
    doc_id: str,
    requete: RequeteAnalyse,
    configuration: ConfigurationGlobale,
    executeurs_personnalises: dict[str, Callable[..., Any]] | None = None,
) -> Analyse:
    """Execute le graphe d'analyse hors Event Loop avec timeout et deduplication."""
    if doc_id not in depot.documents:
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")
    if requete.version not in depot.versions.get(doc_id, {}):
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Version introuvable.")

    agents_demandes: set[str] = (
        set(requete.agents) if requete.agents is not None else set(AGENTS_DISPONIBLES)
    )
    if not agents_demandes.issubset(AGENTS_DISPONIBLES):
        raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Nom d'agent inconnu.")

    async with depot.obtenir_verrou(doc_id):
        if doc_id not in depot.documents:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")
        for aid in depot.analyses_par_doc.get(doc_id, []):
            existante = depot.analyses.get(aid)
            if (
                existante
                and existante.version == requete.version
                and existante.etat in ("en_attente", "en_cours")
            ):
                raise ErreurDocAgent(
                    "ANALYSE_DEJA_EN_COURS",
                    409,
                    "Une analyse est deja en cours sur cette version.",
                )

        segments = list(depot.segments[(doc_id, requete.version)])
        segments_par_id = {s.segment_id: s for s in segments}
        document_cible = depot.documents.get(doc_id)
        version_cible = depot.versions.get(doc_id, {}).get(requete.version)
        analyse_id: str = f"ana_{uuid.uuid4().hex[:10]}"
        analyse = Analyse(
            analyse_id=analyse_id,
            doc_id=doc_id,
            version=requete.version,
            etat="en_cours",
            mode_traitement="heuristique",
            taches=[],
            propositions_emises=0,
            constats=[],
            bornes_atteintes=[],
            debut=horodatage_utc(),
            fin=None,
        )
        controle = ControleAnnulationAnalyse()
        depot.analyses[analyse_id] = analyse
        depot.analyses_par_doc[doc_id].append(analyse_id)
        depot.controles_analyses[analyse_id] = controle

    registre: dict[str, Callable[..., Any]] = {
        "structurer": executer_agent_structurer,
        "editeur": executer_agent_editeur,
        "coherence": executer_agent_coherence,
        "verificateur": executer_agent_verificateur,
        "synthese": executer_agent_synthese,
    }
    if executeurs_personnalises:
        registre.update(executeurs_personnalises)

    # Graphe de dependances avec partage unique BM25 et synthese aval du verificateur (DEC-102, P1, P2)
    graphe: dict[str, set[str]] = {
        "indexation": set(),
        "structurer": {"indexation"},
        "editeur": {"indexation"},
        "coherence": {"indexation"},
        "verificateur": {"structurer", "editeur", "coherence"},
        "synthese": {"indexation", "verificateur"},
    }
    tri = TopologicalSorter(graphe)
    tri.prepare()

    propositions_collectees: list[Proposition] = []
    constats_collectes: list[Constat] = []
    rapport_verif: dict[str, Any] = {}
    verif_resultat_exploitable: bool = False
    contexte_verifie_synthese: ContexteVerifieSynthese | None = None
    synthese_resultat: ResultatSynthese | None = None
    erreurs_partielles: bool = False
    annulation_effective: bool = False
    index_bm25: IndexBM25 | None = None
    echeance: float = time.monotonic() + configuration.pipeline.duree_max_analyse_secondes

    def _lancer_travail_noeud(nom: str) -> asyncio.Task[Any]:
        """Lance l'execution synchrone d'un noeud dans un thread dedie."""
        ev_thread = controle.evenement_thread
        if nom == "indexation":
            if "indexation" in registre:
                return asyncio.create_task(
                    asyncio.to_thread(
                        _appeler_agent_sync,
                        registre["indexation"],
                        segments,
                        annulation=ev_thread,
                    )
                )
            return asyncio.create_task(asyncio.to_thread(IndexBM25, segments))
        if nom == "structurer":
            return asyncio.create_task(
                asyncio.to_thread(
                    _appeler_agent_sync,
                    registre["structurer"],
                    doc_id,
                    requete.version,
                    segments,
                    configuration,
                    annulation=ev_thread,
                    index_bm25=index_bm25,
                )
            )
        if nom == "editeur":
            return asyncio.create_task(
                asyncio.to_thread(
                    _appeler_agent_sync,
                    registre["editeur"],
                    doc_id,
                    requete.version,
                    segments,
                    configuration,
                    annulation=ev_thread,
                    index_bm25=index_bm25,
                )
            )
        if nom == "coherence":
            assert index_bm25 is not None
            return asyncio.create_task(
                asyncio.to_thread(
                    _appeler_agent_sync,
                    registre["coherence"],
                    doc_id,
                    requete.version,
                    segments,
                    index_bm25,
                    configuration,
                    annulation=ev_thread,
                )
            )
        if nom == "verificateur":
            return asyncio.create_task(
                asyncio.to_thread(
                    _appeler_agent_sync,
                    registre["verificateur"],
                    propositions_collectees,
                    segments_par_id,
                    configuration,
                    annulation=ev_thread,
                    constats=constats_collectes,
                    rapport_verification=rapport_verif,
                )
            )
        assert contexte_verifie_synthese is not None
        return asyncio.create_task(
            asyncio.to_thread(
                _executer_noeud_synthese,
                registre["synthese"],
                document_cible,
                version_cible,
                segments,
                contexte_verifie_synthese,
                ev_thread,
                index_bm25,
            )
        )

    def _construire_trace_verif_constats() -> dict[str, Any] | None:
        """Construit un detail de tracabilite lorsque des constats ont ete ecartes ou signales."""
        ecartes = rapport_verif.get("constats_ecartes") or []
        avertis = rapport_verif.get("constats_avertis") or []
        if not ecartes and not avertis:
            return None
        return {
            "code": "PREUVES_CONSTATS_INVALIDEES",
            "message": (
                f"{len(ecartes)} constat(s) ecarte(s) et "
                f"{len(avertis)} constat(s) signale(s) pour preuve(s) invalide(s) ou absente(s)."
            ),
            "constats_ecartes": list(ecartes),
            "constats_avertis": list(avertis),
        }

    def _integrer_resultat_noeud(nom: str, resultat: Any) -> None:
        """Enregistre le resultat type d'un noeud termine sans erreur."""
        nonlocal index_bm25, verif_resultat_exploitable, contexte_verifie_synthese, synthese_resultat
        mode_tache: str = "heuristique"
        erreur_tache: dict[str, Any] | None = None
        if nom == "indexation":
            index_bm25 = resultat
            if doc_id in depot.documents:
                depot.index_recherche[(doc_id, requete.version)] = index_bm25
        elif nom in ("structurer", "editeur"):
            if isinstance(resultat, ResultatAgent):
                propositions_collectees.extend(resultat.propositions)
                mode_tache = resultat.mode_traitement
                if resultat.code_degradation is not None:
                    erreur_tache = {
                        "code": resultat.code_degradation,
                        "message": "Le fournisseur n'a pas produit de resultat exploitable; le mode heuristique a pris le relais.",
                    }
            else:
                propositions_collectees.extend(resultat)
        elif nom == "coherence":
            if isinstance(resultat, ResultatAgent):
                propositions_collectees.extend(resultat.propositions)
                constats_collectes.extend(resultat.constats)
                mode_tache = resultat.mode_traitement
                if resultat.code_degradation is not None:
                    erreur_tache = {
                        "code": resultat.code_degradation,
                        "message": "Le fournisseur n'a pas produit de resultat exploitable; le mode heuristique a pris le relais.",
                    }
            else:
                props, csts = resultat
                propositions_collectees.extend(props)
                constats_collectes.extend(csts)
        elif nom == "verificateur":
            verif_resultat_exploitable = isinstance(resultat, list)
            if verif_resultat_exploitable:
                contexte_verifie_synthese = construire_contexte_verifie_synthese(
                    propositions_collectees,
                    constats_collectes,
                    segments_par_id,
                    rapport_verif,
                )
            erreur_tache = _construire_trace_verif_constats()
        elif nom == "synthese":
            if isinstance(resultat, ResultatSynthese):
                synthese_resultat = resultat
                mode_tache = resultat.mode_traitement
                if resultat.code_degradation is not None:
                    message_degrad = (
                        "L'executeur de synthese a retourne une sortie vide ou nulle; "
                        "le mode heuristique a pris le relais."
                        if resultat.code_degradation == "SYNTHESE_VIDE_REPLI_HEURISTIQUE"
                        else "Le fournisseur n'a pas produit de synthese exploitable; "
                        "le mode heuristique a pris le relais."
                    )
                    erreur_tache = {
                        "code": resultat.code_degradation,
                        "message": message_degrad,
                    }
        analyse.taches.append(
            TacheAnalyse(
                nom=nom,
                etat="terminee",
                mode_traitement=mode_tache,  # type: ignore[arg-type]
                erreur=erreur_tache,
            )
        )

    def _enregistrer_echec_noeud(nom: str, code: str, message: str, exc: Exception | None = None) -> None:
        """Consigne proprement l'echec d'un noeud sans exposer de contenu documentaire."""
        nonlocal erreurs_partielles
        erreurs_partielles = True
        if exc is not None:
            _JOURNAL_ORCHESTRATION.warning(
                "Echec de la tache '%s' (analyse=%s, type=%s)",
                nom,
                analyse_id,
                type(exc).__name__,
            )
        analyse.taches.append(
            TacheAnalyse(
                nom=nom,
                etat="echec",
                mode_traitement="heuristique",
                erreur={"code": code, "message": message},
            )
        )

    def _marquer_noeuds_restants(etat_cible: str) -> None:
        """Marque tous les noeuds non encore traites du graphe avec l'etat indique."""
        deja_traces = {t.nom for t in analyse.taches}
        for nom_graphe in graphe:
            if nom_graphe not in deja_traces:
                analyse.taches.append(
                    TacheAnalyse(
                        nom=nom_graphe,
                        etat=etat_cible,  # type: ignore[arg-type]
                        mode_traitement="heuristique",
                    )
                )

    try:
        while tri.is_active():
            if controle.evenement_async.is_set() or analyse.etat == "annulee":
                annulation_effective = True
                _marquer_noeuds_restants("annulee")
                break

            delai_restant: float = echeance - time.monotonic()
            if delai_restant <= 0.0:
                if "duree" not in analyse.bornes_atteintes:
                    analyse.bornes_atteintes.append("duree")
                erreurs_partielles = True
                controle.declencher()
                _marquer_noeuds_restants("annulee")
                break

            prets = tri.get_ready()
            taches_vague: dict[str, asyncio.Task[Any]] = {}

            for nom in prets:
                if nom != "indexation" and nom not in agents_demandes:
                    analyse.taches.append(
                        TacheAnalyse(nom=nom, etat="ignoree", mode_traitement="heuristique")
                    )
                elif nom == "coherence" and index_bm25 is None:
                    _enregistrer_echec_noeud(
                        "coherence",
                        "DEPENDANCE_ECHOUEE",
                        "L'index de recherche requis n'a pas pu etre construit.",
                    )
                elif nom == "synthese" and not (
                    verif_resultat_exploitable
                    and contexte_verifie_synthese is not None
                    and any(
                        t.nom == "verificateur" and t.etat == "terminee"
                        for t in analyse.taches
                    )
                ):
                    _enregistrer_echec_noeud(
                        "synthese",
                        "DEPENDANCE_ECHOUEE",
                        "La synthese requiert un resultat valide du verificateur.",
                    )
                else:
                    taches_vague[nom] = _lancer_travail_noeud(nom)

            if taches_vague:
                tache_groupe: asyncio.Future[list[Any]] = asyncio.gather(
                    *taches_vague.values(), return_exceptions=True
                )
                tache_annul: asyncio.Task[bool] = asyncio.create_task(
                    controle.evenement_async.wait()
                )
                faites, _ = await asyncio.wait(
                    {tache_groupe, tache_annul},
                    timeout=max(0.0, echeance - time.monotonic()),
                    return_when=asyncio.FIRST_COMPLETED,
                )

                if tache_groupe in faites:
                    tache_annul.cancel()
                    for nom, tache_n in taches_vague.items():
                        exc_n = tache_n.exception()
                        if exc_n is not None:
                            if isinstance(exc_n, Exception):
                                _enregistrer_echec_noeud(
                                    nom,
                                    "ERREUR_TACHE",
                                    "Echec de la tache.",
                                    exc=exc_n,
                                )
                            else:
                                raise exc_n
                        else:
                            _integrer_resultat_noeud(nom, tache_n.result())
                elif tache_annul in faites:
                    annulation_effective = True
                    controle.declencher()
                    tache_groupe.add_done_callback(
                        lambda f: f.exception() if not f.cancelled() else None
                    )
                    for nom, tache_n in taches_vague.items():
                        if tache_n.done() and tache_n.exception() is None:
                            _integrer_resultat_noeud(nom, tache_n.result())
                        else:
                            tache_n.add_done_callback(_consommer_exception_tache)
                            analyse.taches.append(
                                TacheAnalyse(
                                    nom=nom,
                                    etat="annulee",
                                    mode_traitement="heuristique",
                                )
                            )
                    _marquer_noeuds_restants("annulee")
                    break
                else:
                    # Timeout atteint : l'Event Loop reprend immediatement la main
                    tache_annul.cancel()
                    if "duree" not in analyse.bornes_atteintes:
                        analyse.bornes_atteintes.append("duree")
                    erreurs_partielles = True
                    controle.declencher()
                    _JOURNAL_ORCHESTRATION.warning(
                        "Delai maximal d'analyse depasse (analyse=%s)", analyse_id
                    )
                    tache_groupe.add_done_callback(
                        lambda f: f.exception() if not f.cancelled() else None
                    )
                    for nom, tache_n in taches_vague.items():
                        if tache_n.done():
                            exc_n = tache_n.exception()
                            if exc_n is None:
                                _integrer_resultat_noeud(nom, tache_n.result())
                            elif isinstance(exc_n, Exception):
                                _enregistrer_echec_noeud(
                                    nom, "ERREUR_TACHE", "Echec de la tache.", exc=exc_n
                                )
                        else:
                            tache_n.add_done_callback(_consommer_exception_tache)
                            _enregistrer_echec_noeud(
                                nom,
                                "DELAI_DEPASSE",
                                "Delai maximal d'execution depasse.",
                            )
                    _marquer_noeuds_restants("annulee")
                    break

            for nom in prets:
                tri.done(nom)

        if annulation_effective or analyse.etat == "annulee":
            analyse.etat = "annulee"
            analyse.fin = analyse.fin or horodatage_utc()
            return analyse

        # Garde-fou M-03 (INV-09, INV-10) : si des propositions partielles ont ete emises
        # mais que la tache verificateur n'a pas pu s'executer (ex. borne de duree),
        # appliquer tout de meme la verification deterministe du code avant publication.
        verif_terminee = any(
            t.nom == "verificateur" and t.etat == "terminee" for t in analyse.taches
        )
        if (
            (propositions_collectees or constats_collectes)
            and "verificateur" in agents_demandes
            and not verif_terminee
        ):
            await asyncio.to_thread(
                executer_agent_verificateur,
                propositions_collectees,
                segments_par_id,
                configuration,
                None,
                constats_collectes,
                rapport_verif,
            )
            trace_verif = _construire_trace_verif_constats()
            if trace_verif is not None:
                for tache in analyse.taches:
                    if tache.nom == "verificateur" and tache.erreur is None:
                        tache.erreur = trace_verif
                        break

        async with depot.obtenir_verrou(doc_id):
            if doc_id in depot.documents:
                existantes_version = [
                    depot.propositions[pid]
                    for pid in depot.propositions_par_doc.get(doc_id, [])
                    if depot.propositions[pid].version_base == requete.version
                ]
                nouvelles_uniques, remappage_ids = dedupliquer_propositions(
                    propositions_collectees, existantes_version
                )
                for cst in constats_collectes:
                    ids_remappes: list[str] = []
                    for pid_lie in cst.propositions_liees:
                        cible_id = remappage_ids.get(pid_lie, pid_lie)
                        if cible_id not in ids_remappes:
                            ids_remappes.append(cible_id)
                    cst.propositions_liees = ids_remappes

                for prop in nouvelles_uniques:
                    depot.propositions[prop.proposition_id] = prop
                    depot.propositions_par_doc[doc_id].append(prop.proposition_id)

                await asyncio.to_thread(
                    _actualiser_groupes_conflit_version,
                    depot,
                    doc_id,
                    requete.version,
                )
                analyse.propositions_emises = len(nouvelles_uniques)
            else:
                analyse.etat = "annulee"
                analyse.fin = horodatage_utc()
                return analyse

        analyse.constats = constats_collectes
        analyse.synthese = (
            synthese_resultat.synthese
            if synthese_resultat is not None and synthese_resultat.synthese
            else None
        )
        analyse.mode_traitement = (
            "complet"
            if any(
                tache.etat == "terminee" and tache.mode_traitement == "complet"
                for tache in analyse.taches
            )
            else "heuristique"
        )
        analyse.etat = (
            "terminee_avec_erreurs_partielles" if erreurs_partielles else "terminee"
        )
        analyse.fin = horodatage_utc()
        return analyse
    except asyncio.CancelledError:
        controle.declencher()
        analyse.etat = "annulee"
        analyse.fin = horodatage_utc()
        raise
    finally:
        depot.controles_analyses.pop(analyse_id, None)


def annuler_analyse(depot: DepotMemoire, analyse_id: str) -> Analyse:
    """Annule une analyse active ou renvoie 409 ETAT_INVALIDE si deja finale."""
    analyse = depot.analyses.get(analyse_id)
    if analyse is None:
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Analyse introuvable.")
    if analyse.etat not in ("en_attente", "en_cours"):
        raise ErreurDocAgent(
            "ETAT_INVALIDE",
            409,
            "Impossible d'annuler une analyse deja terminee ou annulee.",
        )
    ctrl = depot.controles_analyses.get(analyse_id)
    if ctrl is not None:
        ctrl.declencher()
    analyse.etat = "annulee"
    analyse.fin = horodatage_utc()
    return analyse


def rechercher_dans_version(
    depot: DepotMemoire,
    doc_id: str,
    requete: RequeteRecherche,
    configuration: ConfigurationGlobale,
) -> ResultatRecherche:
    """Execute une recherche BM25 sur une version analysee (DEC-117)."""
    document = depot.documents.get(doc_id)
    if document is None:
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")
    num_version: int = (
        requete.version if requete.version is not None else document.version_courante
    )
    if num_version not in depot.versions.get(doc_id, {}):
        raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Version introuvable.")

    k_val: int = (
        requete.k if requete.k is not None else configuration.pipeline.recherche_k_defaut
    )
    if k_val < 1 or k_val > configuration.pipeline.recherche_k_max:
        raise ErreurDocAgent(
            "REQUETE_INVALIDE",
            400,
            "Le parametre k depasse les bornes configurees.",
        )

    index_bm25: IndexBM25 | None = depot.index_recherche.get((doc_id, num_version))
    if index_bm25 is None:
        raise ErreurDocAgent(
            "INDEX_NON_DISPONIBLE",
            409,
            "Cette version n'est pas encore indexee : lancez une analyse prealable.",
        )
    elements = index_bm25.rechercher(requete.requete, k=k_val)
    return ResultatRecherche(
        version=num_version,
        mode_traitement="heuristique",
        elements=elements,
    )

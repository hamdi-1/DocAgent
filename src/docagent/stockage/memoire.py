"""Depot en memoire de processus avec verrou par document (DEC-112, M-13, DEC-117)."""

import asyncio
import threading
from typing import Any

from docagent.noyau.schemas import (
    Analyse,
    Document,
    GroupeConflit,
    Proposition,
    Segment,
    Version,
)


class ControleAnnulationAnalyse:
    """Controle cooperatif d'annulation pour une analyse en cours."""

    def __init__(self) -> None:
        """Initialise les signaux asynchrone et thread-safe d'annulation."""
        self.evenement_async: asyncio.Event = asyncio.Event()
        self.evenement_thread: threading.Event = threading.Event()

    def declencher(self) -> None:
        """Signale l'annulation a la boucle asyncio et aux threads cooperatifs."""
        self.evenement_thread.set()
        self.evenement_async.set()


class DepotMemoire:
    """Conserve les ressources en memoire pendant la duree de vie du service."""

    def __init__(self) -> None:
        """Initialise les structures de conservation en memoire."""
        self.documents: dict[str, Document] = {}
        self.proprietaires_documents: dict[str, str] = {}
        self.versions: dict[str, dict[int, Version]] = {}
        self.segments: dict[tuple[str, int], list[Segment]] = {}
        self.correspondances_positions: dict[tuple[str, int, str], list[int]] = {}
        self.propositions: dict[str, Proposition] = {}
        self.propositions_par_doc: dict[str, list[str]] = {}
        self.groupes_conflit: dict[str, list[GroupeConflit]] = {}
        self.analyses: dict[str, Analyse] = {}
        self.analyses_par_doc: dict[str, list[str]] = {}
        self.controles_analyses: dict[str, ControleAnnulationAnalyse] = {}
        # Index BM25 conserves uniquement pour les versions analysees (DEC-117)
        self.index_recherche: dict[tuple[str, int], Any] = {}
        self._verrous_doc: dict[str, asyncio.Lock] = {}

    def obtenir_verrou(self, doc_id: str) -> asyncio.Lock:
        """Retourne un verrou asynchrone dedie au document pour l'atomicite (M-13)."""
        if doc_id not in self._verrous_doc:
            self._verrous_doc[doc_id] = asyncio.Lock()
        return self._verrous_doc[doc_id]

    def autoriser_document(self, doc_id: str, proprietaire_id: str) -> bool:
        """Verifie le proprietaire; les depots de test locaux appartiennent a local."""
        return self.proprietaires_documents.get(doc_id, "local") == proprietaire_id

    def supprimer_document(self, doc_id: str) -> bool:
        """Retire logiquement un document et toutes ses donnees associees en memoire."""
        if doc_id not in self.documents:
            return False
        del self.documents[doc_id]
        self.proprietaires_documents.pop(doc_id, None)
        versions_doc = self.versions.pop(doc_id, {})
        for num_version in versions_doc:
            segs = self.segments.pop((doc_id, num_version), [])
            for seg in segs:
                self.correspondances_positions.pop((doc_id, num_version, seg.segment_id), None)
            self.index_recherche.pop((doc_id, num_version), None)
        for prop_id in self.propositions_par_doc.pop(doc_id, []):
            self.propositions.pop(prop_id, None)
        self.groupes_conflit.pop(doc_id, None)
        for analyse_id in self.analyses_par_doc.pop(doc_id, []):
            ctrl = self.controles_analyses.pop(analyse_id, None)
            if ctrl is not None:
                ctrl.declencher()
            self.analyses.pop(analyse_id, None)
        self._verrous_doc.pop(doc_id, None)
        return True

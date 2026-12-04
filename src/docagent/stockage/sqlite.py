"""Depot SQLite durable pour les donnees de travail de DocAgent."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any
import uuid

from docagent.noyau.schemas import (
    Analyse,
    Document,
    GroupeConflit,
    Proposition,
    Segment,
    Version,
)
from docagent.recherche.bm25 import IndexBM25
from docagent.stockage.memoire import DepotMemoire


class DepotSQLite(DepotMemoire):
    """Depot compatible avec le depot memoire, persiste dans une base SQLite."""

    def __init__(self, chemin: Path) -> None:
        """Ouvre ou initialise la base et recharge ses ressources en memoire.

        Args:
            chemin: Chemin du fichier SQLite situe sur un stockage persistant.
        """
        super().__init__()
        self.chemin: Path = chemin
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.proprietaires_documents: dict[str, str] = {}
        self._verrou_persistance: threading.RLock = threading.RLock()
        with self._verrou_persistance, self._connexion() as connexion:
            connexion.execute(
                "CREATE TABLE IF NOT EXISTS objets ("
                "type TEXT NOT NULL, cle TEXT NOT NULL, valeur TEXT NOT NULL, "
                "PRIMARY KEY (type, cle))"
            )
            connexion.execute(
                "CREATE TABLE IF NOT EXISTS sessions ("
                "jeton_hash TEXT PRIMARY KEY, proprietaire_id TEXT NOT NULL, "
                "cree_le INTEGER NOT NULL, expire_le INTEGER NOT NULL, "
                "jeton_csrf TEXT NOT NULL DEFAULT '')"
            )
            colonnes_sessions = {
                str(ligne["name"])
                for ligne in connexion.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if "jeton_csrf" not in colonnes_sessions:
                connexion.execute(
                    "ALTER TABLE sessions ADD COLUMN jeton_csrf TEXT NOT NULL DEFAULT ''"
                )
            connexion.execute(
                "CREATE TABLE IF NOT EXISTS limites_requetes ("
                "jeton_hash TEXT NOT NULL, categorie TEXT NOT NULL, "
                "debut_fenetre INTEGER NOT NULL, nombre INTEGER NOT NULL, "
                "PRIMARY KEY (jeton_hash, categorie, debut_fenetre))"
            )
            connexion.execute("PRAGMA user_version = 1")
        self._charger()

    @contextmanager
    def _connexion(self) -> Iterator[sqlite3.Connection]:
        """Ouvre une connexion SQLite controlee, valide ou annule et la ferme toujours."""
        connexion = sqlite3.connect(self.chemin, timeout=10.0)
        connexion.row_factory = sqlite3.Row
        try:
            connexion.execute("PRAGMA foreign_keys = ON")
            connexion.execute("PRAGMA journal_mode = WAL")
            connexion.execute("PRAGMA synchronous = FULL")
            with connexion:
                yield connexion
        finally:
            connexion.close()

    @staticmethod
    def _cle(*parties: str | int) -> str:
        """Encode sans ambiguite une cle composee."""
        return json.dumps(parties, ensure_ascii=False, separators=(",", ":"))

    def _charger(self) -> None:
        """Recharge les entites metier et reconstruit les index BM25 termines."""
        with self._verrou_persistance:
            with self._connexion() as connexion:
                lignes = connexion.execute(
                    "SELECT type, cle, valeur FROM objets ORDER BY type, cle"
                ).fetchall()
            cles_index: list[tuple[str, int]] = []
            for ligne in lignes:
                type_objet = str(ligne["type"])
                cle = json.loads(str(ligne["cle"]))
                valeur = str(ligne["valeur"])
                if type_objet == "document":
                    document = Document.model_validate_json(valeur)
                    self.documents[document.doc_id] = document
                elif type_objet == "version":
                    version = Version.model_validate_json(valeur)
                    self.versions.setdefault(version.doc_id, {})[version.version] = version
                elif type_objet == "segment":
                    segment = Segment.model_validate_json(valeur)
                    self.segments.setdefault((segment.doc_id, segment.version), []).append(segment)
                elif type_objet == "correspondance":
                    doc_id, version, segment_id = cle
                    self.correspondances_positions[(doc_id, version, segment_id)] = json.loads(valeur)
                elif type_objet == "proposition":
                    proposition = Proposition.model_validate_json(valeur)
                    self.propositions[proposition.proposition_id] = proposition
                    self.propositions_par_doc.setdefault(proposition.doc_id, []).append(
                        proposition.proposition_id
                    )
                elif type_objet == "groupe":
                    groupe = GroupeConflit.model_validate_json(valeur)
                    self.groupes_conflit.setdefault(str(cle[0]), []).append(groupe)
                elif type_objet == "analyse":
                    analyse = Analyse.model_validate_json(valeur)
                    self.analyses[analyse.analyse_id] = analyse
                    self.analyses_par_doc.setdefault(analyse.doc_id, []).append(analyse.analyse_id)
                elif type_objet == "proprietaire":
                    doc_id, = cle
                    self.proprietaires_documents[doc_id] = valeur
                elif type_objet == "index":
                    doc_id, version = cle
                    cles_index.append((doc_id, version))

            for segments in self.segments.values():
                segments.sort(key=lambda segment: segment.ordre)
            for analyse_ids in self.analyses_par_doc.values():
                analyse_ids.sort(key=lambda analyse_id: self.analyses[analyse_id].debut)
            for doc_id, numero_version in cles_index:
                segments = self.segments.get((doc_id, numero_version), [])
                if segments:
                    self.index_recherche[(doc_id, numero_version)] = IndexBM25(segments)
            for doc_id in self.documents:
                self.versions.setdefault(doc_id, {})
                self.propositions_par_doc.setdefault(doc_id, [])
                self.groupes_conflit.setdefault(doc_id, [])
                self.analyses_par_doc.setdefault(doc_id, [])
                self.proprietaires_documents.setdefault(doc_id, "local")

    def persister(self) -> None:
        """Ecrit atomiquement l'etat metier, les decisions et les index actifs.

        Les commandes d'analyse en cours ne sont pas restaurees apres un arret;
        elles sont marquees echouees au prochain chargement.
        """
        with self._verrou_persistance:
            objets: list[tuple[str, str, str]] = []

            def ajouter(type_objet: str, cle: str, modele: Any) -> None:
                """Ajoute le modele serialize au prochain snapshot atomique."""
                objets.append((type_objet, cle, modele.model_dump_json()))

            for doc_id, document in list(self.documents.items()):
                ajouter("document", self._cle(doc_id), document)
                proprietaire = self.proprietaires_documents.get(doc_id, "local")
                objets.append(("proprietaire", self._cle(doc_id), proprietaire))
            for doc_id, versions in list(self.versions.items()):
                for version in list(versions.values()):
                    ajouter("version", self._cle(doc_id, version.version), version)
            for (doc_id, numero), segments in list(self.segments.items()):
                for segment in list(segments):
                    ajouter("segment", self._cle(doc_id, numero, segment.segment_id), segment)
            for (doc_id, numero, segment_id), correspondance in list(
                self.correspondances_positions.items()
            ):
                objets.append((
                    "correspondance",
                    self._cle(doc_id, numero, segment_id),
                    json.dumps(correspondance, separators=(",", ":")),
                ))
            for proposition in list(self.propositions.values()):
                ajouter("proposition", self._cle(proposition.proposition_id), proposition)
            for doc_id, groupes in list(self.groupes_conflit.items()):
                for index, groupe in enumerate(list(groupes)):
                    ajouter("groupe", self._cle(doc_id, index), groupe)
            for analyse in list(self.analyses.values()):
                etat = analyse.model_copy(deep=True)
                if etat.etat in ("en_attente", "en_cours"):
                    etat.etat = "echouee"
                    etat.fin = etat.fin or etat.debut
                    for tache in etat.taches:
                        if tache.etat in ("en_attente", "en_cours"):
                            tache.etat = "echec"
                ajouter("analyse", self._cle(analyse.analyse_id), etat)
            for doc_id, version in list(self.index_recherche):
                objets.append(("index", self._cle(doc_id, version), "{}"))

            with self._connexion() as connexion:
                connexion.execute("BEGIN IMMEDIATE")
                connexion.execute("DELETE FROM objets")
                connexion.executemany(
                    "INSERT INTO objets(type, cle, valeur) VALUES (?, ?, ?)", objets
                )

    def creer_session(
        self,
        jeton: str,
        duree_secondes: int = 2_592_000,
        jeton_csrf: str | None = None,
    ) -> str:
        """Cree une session visiteur et retourne son identifiant proprietaire.

        Args:
            jeton: Secret aleatoire du cookie HttpOnly, jamais stocke en clair.
            duree_secondes: Duree de validite maximale de la session.
            jeton_csrf: Jeton CSRF distinct associe a la session pour les ecritures.
        """
        maintenant = int(time.time())
        proprietaire_id = f"usr_{uuid.uuid4().hex}"
        csrf_effectif = jeton_csrf if jeton_csrf else secrets.token_urlsafe(32)
        with self._verrou_persistance, self._connexion() as connexion:
            connexion.execute(
                "INSERT INTO sessions(jeton_hash, proprietaire_id, cree_le, expire_le, jeton_csrf) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    self._hachage_jeton(jeton),
                    proprietaire_id,
                    maintenant,
                    maintenant + duree_secondes,
                    csrf_effectif,
                ),
            )
        return proprietaire_id

    def obtenir_session(self, jeton: str) -> tuple[str, str] | None:
        """Retourne (proprietaire_id, jeton_csrf) pour un cookie de session valide."""
        if not jeton or len(jeton) > 512 or not jeton.isascii():
            return None
        empreinte = self._hachage_jeton(jeton)
        with self._verrou_persistance, self._connexion() as connexion:
            ligne = connexion.execute(
                "SELECT proprietaire_id, jeton_csrf FROM sessions "
                "WHERE jeton_hash = ? AND expire_le > ?",
                (empreinte, int(time.time())),
            ).fetchone()
            if ligne is None:
                return None
            proprietaire_id = str(ligne["proprietaire_id"])
            jeton_csrf = str(ligne["jeton_csrf"] or "")
            if not jeton_csrf:
                jeton_csrf = secrets.token_urlsafe(32)
                connexion.execute(
                    "UPDATE sessions SET jeton_csrf = ? WHERE jeton_hash = ?",
                    (jeton_csrf, empreinte),
                )
        return proprietaire_id, jeton_csrf

    def proprietaire_session(self, jeton: str) -> str | None:
        """Retourne le proprietaire associe a un jeton valide et non expire."""
        session = self.obtenir_session(jeton)
        return session[0] if session is not None else None

    def session_valide(self, jeton: str) -> bool:
        """Indique si le jeton correspond a une session active."""
        return self.proprietaire_session(jeton) is not None

    def autoriser_document(self, doc_id: str, proprietaire_id: str) -> bool:
        """Verifie que le document appartient a la session appelante."""
        return self.proprietaires_documents.get(doc_id) == proprietaire_id

    def supprimer_document(self, doc_id: str) -> bool:
        """Supprime le document de la memoire et de la prochaine transaction."""
        with self._verrou_persistance:
            resultat = super().supprimer_document(doc_id)
            self.proprietaires_documents.pop(doc_id, None)
            return resultat

    def limiter_requete(
        self,
        jeton: str,
        categorie: str,
        fenetre_secondes: int,
        maximum: int,
    ) -> bool:
        """Compte atomiquement une requete dans une fenetre persistante.

        Retourne False lorsque la limite de la session est atteinte.
        """
        debut = int(time.time()) // fenetre_secondes * fenetre_secondes
        empreinte = self._hachage_jeton(jeton)
        with self._verrou_persistance, self._connexion() as connexion:
            connexion.execute("BEGIN IMMEDIATE")
            connexion.execute(
                "DELETE FROM limites_requetes WHERE categorie = ? AND debut_fenetre < ?",
                (categorie, debut - fenetre_secondes * 2),
            )
            ligne = connexion.execute(
                "SELECT nombre FROM limites_requetes "
                "WHERE jeton_hash = ? AND categorie = ? AND debut_fenetre = ?",
                (empreinte, categorie, debut),
            ).fetchone()
            nombre = int(ligne["nombre"]) if ligne is not None else 0
            if nombre >= maximum:
                return False
            connexion.execute(
                "INSERT INTO limites_requetes(jeton_hash, categorie, debut_fenetre, nombre) "
                "VALUES (?, ?, ?, 1) ON CONFLICT(jeton_hash, categorie, debut_fenetre) "
                "DO UPDATE SET nombre = nombre + 1",
                (empreinte, categorie, debut),
            )
        return True

    @staticmethod
    def _hachage_jeton(jeton: str) -> str:
        """Retourne l'empreinte SHA-256 d'un jeton de session."""
        return hashlib.sha256(jeton.encode("utf-8")).hexdigest()

"""Fabrique de l'application FastAPI DocAgent (Blocs A + B)."""

import asyncio
import base64
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
import json
import os
import re
import secrets
from pathlib import Path
from typing import Any
import uuid

from fastapi import FastAPI, File, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from docagent.api.securite import (
    CSP_API_JSON,
    ENTETES_SECURITE_COMMUNS,
    ContexteSecuriteLocale,
    MiddlewareSecuriteLocale,
    construire_csp_interface,
)
from docagent.client.interface import construire_page_html
from docagent.ingestion.lecteur import valider_nom_fichier_import
from docagent.noyau.configuration import ConfigurationGlobale
from docagent.noyau.erreurs import ErreurDocAgent
from docagent.noyau.journalisation import creer_journal, masquer_secrets
from docagent.noyau.schemas import (
    Analyse,
    Diff,
    Document,
    Proposition,
    ReponsePaginee,
    RequeteAnalyse,
    RequeteApplication,
    RequeteDecision,
    RequeteRecherche,
    ResultatApplication,
    ResultatRecherche,
    Sante,
    Version,
    horodatage_utc,
)
from docagent.orchestration.coordinateur import (
    annuler_analyse,
    importer_document,
    lancer_analyse,
    rechercher_dans_version,
    supprimer_document_orchestre,
)
from docagent.propositions.service import (
    appliquer_decision,
    calculer_diff,
    simuler_ou_appliquer,
)
from docagent.stockage.memoire import DepotMemoire

MOTIF_CURSEUR_B64: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
TAILLE_BLOC_LECTURE_OCTETS: int = 65536


def encoder_curseur_pagination(contexte: list[Any], index_suivant: int) -> str:
    """Serialise un curseur opaque JSON en Base64 URL-safe sans separateur fragile."""
    charge = json.dumps(
        {"ctx": contexte, "idx": index_suivant},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return base64.urlsafe_b64encode(charge).decode("ascii")


def decoder_curseur_pagination(
    curseur: str,
    contexte_attendu: list[Any],
    taille_totale: int,
) -> int:
    """Decode et valide strictement un curseur opaque (API_CONTRACT.md §2.1)."""
    if (
        not curseur
        or len(curseur) > 2048
        or len(curseur) % 4 != 0
        or not MOTIF_CURSEUR_B64.match(curseur)
    ):
        raise ErreurDocAgent(
            "CURSEUR_INVALIDE",
            400,
            "Curseur de pagination invalide ou expire.",
        )
    try:
        brut = base64.urlsafe_b64decode(curseur.encode("ascii"))
        if base64.urlsafe_b64encode(brut).decode("ascii") != curseur:
            raise ValueError("Representation Base64 alteree")
        donnees = json.loads(brut.decode("utf-8"))
    except Exception as exc:
        raise ErreurDocAgent(
            "CURSEUR_INVALIDE",
            400,
            "Curseur de pagination invalide ou expire.",
        ) from exc

    if not isinstance(donnees, dict) or set(donnees.keys()) != {"ctx", "idx"}:
        raise ErreurDocAgent(
            "CURSEUR_INVALIDE",
            400,
            "Curseur de pagination invalide ou expire.",
        )
    idx = donnees["idx"]
    if (
        donnees["ctx"] != contexte_attendu
        or type(idx) is not int
        or idx < 1
        or idx > taille_totale
    ):
        raise ErreurDocAgent(
            "CURSEUR_INVALIDE",
            400,
            "Curseur de pagination invalide ou expire.",
        )
    return idx


def _verifier_parametres_requete(request: Request, autorises: set[str]) -> None:
    """Rejette tout parametre de requete inconnu (API_CONTRACT.md §2.1)."""
    inconnus = set(request.query_params.keys()) - autorises
    if inconnus:
        raise ErreurDocAgent(
            "REQUETE_INVALIDE",
            400,
            "Parametre de requete inconnu.",
        )


def _paginer(
    elements: list[Any],
    ressource: str | list[Any],
    limite: int | None,
    curseur: str | None,
    configuration: ConfigurationGlobale,
) -> ReponsePaginee:
    """Pagine une liste ordonnee par curseur opaque robuste (API_CONTRACT.md §2.1)."""
    lim: int = configuration.pipeline.pagination_limite_defaut if limite is None else limite
    if lim < 1 or lim > configuration.pipeline.pagination_limite_max:
        raise ErreurDocAgent(
            "REQUETE_INVALIDE",
            400,
            "Le parametre limite est hors bornes.",
        )
    contexte_liste: list[Any] = (
        [ressource] if isinstance(ressource, str) else list(ressource)
    )
    debut: int = 0
    if curseur is not None:
        debut = decoder_curseur_pagination(curseur, contexte_liste, len(elements))

    page = elements[debut : debut + lim]
    suivant: str | None = None
    if debut + lim < len(elements):
        suivant = encoder_curseur_pagination(contexte_liste, debut + lim)
    return ReponsePaginee(elements=page, suivant=suivant)


def creer_application(
    configuration: ConfigurationGlobale,
    depot: DepotMemoire | None = None,
    contexte_securite: ContexteSecuriteLocale | None = None,
    action_fermeture: Callable[[], None] | None = None,
) -> FastAPI:
    """Construit l'instance FastAPI avec securite locale DEC-116 et routes /v1."""
    depot_actif: DepotMemoire = depot or DepotMemoire()
    ctx_sec: ContexteSecuriteLocale = contexte_securite or ContexteSecuriteLocale()
    secrets_connus: list[str] = [ctx_sec.jeton_session]
    if ctx_sec.cle_api:
        secrets_connus.append(ctx_sec.cle_api)
    journal, filtre_secrets = creer_journal("docagent.api", secrets_connus)

    @asynccontextmanager
    async def cycle_de_vie(_app: FastAPI) -> AsyncIterator[None]:
        """Gere le cycle de vie FastAPI et execute le nettoyage a la fermeture."""
        try:
            yield
        finally:
            if action_fermeture is not None:
                action_fermeture()

    app = FastAPI(
        title="DocAgent",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        lifespan=cycle_de_vie,
    )
    app.state.configuration = configuration
    app.state.depot = depot_actif
    app.state.securite = ctx_sec
    app.state.journal = journal
    app.state.filtre_secrets = filtre_secrets
    app.state.executeurs_agents = None
    dossier_frontend = Path(
        os.environ.get(
            "DOCAGENT_FRONTEND_DIR", str(Path.cwd() / "frontend" / "dist")
        )
    )
    if (dossier_frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dossier_frontend / "assets"), name="assets")

    app.add_middleware(
        MiddlewareSecuriteLocale,
        contexte=ctx_sec,
        depot=depot_actif,
        limites=configuration.pipeline,
    )

    def _proprietaire_requete(request: Request) -> str:
        """Retourne le proprietaire authentifie par le middleware."""
        return str(getattr(request.state, "proprietaire_id", "local"))

    def _verifier_proprietaire_document(request: Request, doc_id: str) -> None:
        """Masque les documents d'une autre session comme des ressources absentes."""
        if doc_id not in depot_actif.documents:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")
        if not depot_actif.autoriser_document(doc_id, _proprietaire_requete(request)):
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Document introuvable.")

    def _entetes_erreur_api() -> dict[str, str]:
        """Construit les en-tetes de securite standard pour les reponses d'erreur JSON."""
        entetes = dict(ENTETES_SECURITE_COMMUNS)
        entetes["Content-Security-Policy"] = CSP_API_JSON
        return entetes

    @app.exception_handler(ErreurDocAgent)
    async def gerer_erreur_metier(request: Request, exc: ErreurDocAgent) -> JSONResponse:
        """Retourne le format d'erreur uniforme sans secret ni contenu documentaire."""
        req_id: str = uuid.uuid4().hex[:12]
        message_sur: str = masquer_secrets(exc.message, secrets_connus)
        journal.warning("Erreur metier %s (%s) req=%s", exc.code, exc.statut_http, req_id)
        return JSONResponse(
            status_code=exc.statut_http,
            content={
                "erreur": {
                    "code": exc.code,
                    "message": message_sur,
                    "details": exc.details,
                    "requete_id": req_id,
                }
            },
            headers=_entetes_erreur_api(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def gerer_erreur_http(
        request: Request, exc: StarletteHTTPException
    ) -> Response:
        """Uniformise les erreurs HTTP 404, 405, 400... selon API_CONTRACT.md §8."""
        chemin_requete: str = request.url.path
        if (
            exc.status_code == 404
            and request.method == "GET"
            and (dossier_frontend / "index.html").is_file()
            and not (
                chemin_requete == "/v1"
                or chemin_requete.startswith("/v1/")
                or chemin_requete == "/__docagent_token"
                or chemin_requete.startswith("/__docagent_token/")
                or chemin_requete.startswith("/assets/")
            )
        ):
            try:
                return await _servir_route_frontend(chemin_requete.lstrip("/"), request)
            except ErreurDocAgent as err:
                return await gerer_erreur_metier(request, err)
        req_id: str = uuid.uuid4().hex[:12]
        table_codes: dict[int, tuple[str, str]] = {
            400: ("REQUETE_INVALIDE", "Requete HTTP invalide ou malformee."),
            403: ("ACCES_REFUSE", "Acces refuse."),
            404: ("RESSOURCE_INTROUVABLE", "Ressource ou route introuvable."),
            405: (
                "METHODE_NON_AUTORISEE",
                "Methode HTTP non autorisee sur cette ressource.",
            ),
            413: (
                "FICHIER_TROP_GRAND",
                "La taille de la requete depasse la limite autorisee.",
            ),
            415: (
                "FORMAT_NON_SUPPORTE",
                "Format ou type de contenu non pris en charge.",
            ),
            422: ("REQUETE_INVALIDE", "Parametres ou corps de requete invalides."),
        }
        if exc.status_code >= 500:
            code, message = ("ERREUR_INTERNE", "Erreur interne du service.")
            journal.error("Erreur HTTP interne %s req=%s", exc.status_code, req_id)
        else:
            code, message = table_codes.get(
                exc.status_code,
                ("REQUETE_INVALIDE", "Requete refusee."),
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "erreur": {
                    "code": code,
                    "message": message,
                    "details": [],
                    "requete_id": req_id,
                }
            },
            headers=_entetes_erreur_api(),
        )

    @app.exception_handler(RequestValidationError)
    async def gerer_erreur_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Traduit les erreurs de validation Pydantic en 400 REQUETE_INVALIDE."""
        req_id: str = uuid.uuid4().hex[:12]
        details = [
            {"champ": ".".join(str(p) for p in err.get("loc", ())), "type": err.get("type", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=400,
            content={
                "erreur": {
                    "code": "REQUETE_INVALIDE",
                    "message": "Parametres ou corps de requete invalides.",
                    "details": details,
                    "requete_id": req_id,
                }
            },
            headers=_entetes_erreur_api(),
        )

    @app.exception_handler(UnicodeDecodeError)
    async def gerer_erreur_encodage_requete(
        request: Request, exc: UnicodeDecodeError
    ) -> JSONResponse:
        """Convertit les corps de requete non UTF-8 en 400 REQUETE_INVALIDE."""
        req_id: str = uuid.uuid4().hex[:12]
        return JSONResponse(
            status_code=400,
            content={
                "erreur": {
                    "code": "REQUETE_INVALIDE",
                    "message": "Encodage de requete invalide (UTF-8 requis).",
                    "details": [],
                    "requete_id": req_id,
                }
            },
            headers=_entetes_erreur_api(),
        )

    @app.exception_handler(Exception)
    async def gerer_erreur_interne(request: Request, exc: Exception) -> JSONResponse:
        """Retourne une erreur 500 generique sans detail interne ni secret."""
        req_id: str = uuid.uuid4().hex[:12]
        journal.error(
            "Erreur interne non geree (%s) req=%s", type(exc).__name__, req_id
        )
        return JSONResponse(
            status_code=500,
            content={
                "erreur": {
                    "code": "ERREUR_INTERNE",
                    "message": "Erreur interne du service.",
                    "details": [],
                    "requete_id": req_id,
                }
            },
            headers=_entetes_erreur_api(),
        )

    @app.get("/v1/sante", response_model=Sante)
    async def lire_sante(request: Request) -> Sante:
        """Retourne l'etat du service et les modes disponibles sans secret."""
        _verifier_parametres_requete(request, set())
        modes: list[str] = sorted(
            {f.mode for f in configuration.modeles.fournisseurs.values() if f.actif}
        )
        if not modes:
            modes = ["heuristique"]
        return Sante(statut="ok", modes_disponibles=modes, horodatage=horodatage_utc())

    @app.post("/v1/documents", response_model=Document, status_code=201)
    async def creer_document(request: Request, fichier: UploadFile = File(...)) -> Document:
        """Importe un document TXT ou Markdown en verifiant les bornes avant traitement."""
        nom_fichier: str = fichier.filename or ""
        valider_nom_fichier_import(nom_fichier)

        limite_octets: int = configuration.pipeline.taille_max_fichier_octets
        morceaux: list[bytes] = []
        total_lu: int = 0
        while True:
            bloc: bytes = await fichier.read(
                min(TAILLE_BLOC_LECTURE_OCTETS, limite_octets - total_lu + 1)
            )
            if not bloc:
                break
            total_lu += len(bloc)
            if total_lu > limite_octets:
                raise ErreurDocAgent(
                    "FICHIER_TROP_GRAND",
                    413,
                    "La taille du fichier depasse la limite configuree.",
                )
            morceaux.append(bloc)

        contenu: bytes = b"".join(morceaux)
        document = await asyncio.to_thread(
            importer_document,
            depot=depot_actif,
            nom_fichier=nom_fichier,
            contenu_octets=contenu,
            configuration=configuration,
            proprietaire_id=_proprietaire_requete(request),
        )
        if hasattr(depot_actif, "persister"):
            depot_actif.persister()  # type: ignore[attr-defined]
        return document

    @app.get("/v1/documents", response_model=ReponsePaginee)
    async def lister_documents(
        request: Request,
        limite: int | None = Query(default=None),
        curseur: str | None = Query(default=None),
    ) -> ReponsePaginee:
        """Liste les documents par date de creation puis doc_id."""
        _verifier_parametres_requete(request, {"limite", "curseur"})
        proprietaire = _proprietaire_requete(request)
        docs = sorted(
            [d for d in depot_actif.documents.values()
             if depot_actif.autoriser_document(d.doc_id, proprietaire)],
            key=lambda d: (d.cree_le, d.doc_id),
        )
        return _paginer(
            [d.model_dump() for d in docs],
            ["documents"],
            limite,
            curseur,
            configuration,
        )

    @app.get("/v1/documents/{doc_id}", response_model=Document)
    async def lire_document(doc_id: str, request: Request) -> Document:
        """Retourne les metadonnees et la version courante d'un document."""
        _verifier_parametres_requete(request, set())
        _verifier_proprietaire_document(request, doc_id)
        return depot_actif.documents[doc_id]

    @app.delete("/v1/documents/{doc_id}", status_code=204)
    async def supprimer_document(doc_id: str, request: Request) -> Response:
        """Supprime logiquement le document et ses structures en memoire."""
        _verifier_proprietaire_document(request, doc_id)
        supprimer_document_orchestre(depot_actif, doc_id)
        if hasattr(depot_actif, "persister"):
            depot_actif.persister()  # type: ignore[attr-defined]
        return Response(status_code=204)

    @app.get("/v1/documents/{doc_id}/versions", response_model=ReponsePaginee)
    async def lister_versions(
        doc_id: str,
        request: Request,
        limite: int | None = Query(default=None),
        curseur: str | None = Query(default=None),
    ) -> ReponsePaginee:
        """Liste les versions d'un document par numero croissant."""
        _verifier_parametres_requete(request, {"limite", "curseur"})
        _verifier_proprietaire_document(request, doc_id)
        versions = [
            depot_actif.versions[doc_id][num].model_dump(exclude={"contenu"})
            for num in sorted(depot_actif.versions[doc_id].keys())
        ]
        return _paginer(
            versions,
            ["versions", doc_id],
            limite,
            curseur,
            configuration,
        )

    @app.get("/v1/documents/{doc_id}/versions/{version}", response_model=Version)
    async def lire_version(doc_id: str, version: int, request: Request) -> Version:
        """Retourne le contenu, le hash et la hierarchie d'une version."""
        _verifier_parametres_requete(request, set())
        if version < 1:
            raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Numero de version invalide.")
        _verifier_proprietaire_document(request, doc_id)
        ver = depot_actif.versions.get(doc_id, {}).get(version)
        if ver is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Version introuvable.")
        return ver

    @app.get("/v1/documents/{doc_id}/versions/{version}/segments", response_model=ReponsePaginee)
    async def lister_segments(
        doc_id: str,
        version: int,
        request: Request,
        limite: int | None = Query(default=None),
        curseur: str | None = Query(default=None),
    ) -> ReponsePaginee:
        """Retourne les segments deja calcules d'une version (sans effet de bord)."""
        _verifier_parametres_requete(request, {"limite", "curseur"})
        if version < 1:
            raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Numero de version invalide.")
        _verifier_proprietaire_document(request, doc_id)
        if (doc_id, version) not in depot_actif.segments:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Version introuvable.")
        segs = [s.model_dump() for s in depot_actif.segments[(doc_id, version)]]
        return _paginer(
            segs,
            ["segments", doc_id, version],
            limite,
            curseur,
            configuration,
        )

    @app.get("/v1/documents/{doc_id}/versions/{version}/diff", response_model=Diff)
    async def lire_diff(
        doc_id: str,
        version: int,
        request: Request,
        contre: int = Query(..., ge=1),
    ) -> Diff:
        """Calcule un diff lisible entre deux versions d'un document."""
        _verifier_parametres_requete(request, {"contre"})
        if version < 1:
            raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Numero de version invalide.")
        _verifier_proprietaire_document(request, doc_id)
        v1 = depot_actif.versions.get(doc_id, {}).get(version)
        v2 = depot_actif.versions.get(doc_id, {}).get(contre)
        if v1 is None or v2 is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Version introuvable.")
        return await asyncio.to_thread(
            calculer_diff, version, contre, v1.contenu or "", v2.contenu or ""
        )

    @app.get("/v1/documents/{doc_id}/versions/{version}/export")
    async def exporter_version(
        doc_id: str,
        version: int,
        request: Request,
        format: str = Query(default="md"),
    ) -> Response:
        """Exporte une version du document (md/txt) ou un rapport structure (json)."""
        _verifier_parametres_requete(request, {"format"})
        if version < 1:
            raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Numero de version invalide.")
        if format not in ("md", "txt", "json"):
            raise ErreurDocAgent(
                "REQUETE_INVALIDE",
                400,
                "Format d'export non pris en charge (formats autorises : md, txt, json).",
            )
        _verifier_proprietaire_document(request, doc_id)
        doc = depot_actif.documents[doc_id]
        ver = depot_actif.versions.get(doc_id, {}).get(version)
        if ver is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Version introuvable.")

        nom_fichier = f"{doc_id}_v{version}.{format}"
        entetes = {"Content-Disposition": f'attachment; filename="{nom_fichier}"'}
        if format in ("md", "txt"):
            type_media = (
                "text/markdown; charset=utf-8"
                if format == "md"
                else "text/plain; charset=utf-8"
            )
            return Response(
                content=(ver.contenu or "").encode("utf-8"),
                media_type=type_media,
                headers=entetes,
            )

        analyses_version = [
            depot_actif.analyses[aid]
            for aid in depot_actif.analyses_par_doc.get(doc_id, [])
            if aid in depot_actif.analyses and depot_actif.analyses[aid].version == version
        ]
        derniere_analyse = analyses_version[-1] if analyses_version else None
        props_version = [
            depot_actif.propositions[pid].model_dump()
            for pid in depot_actif.propositions_par_doc.get(doc_id, [])
            if pid in depot_actif.propositions
            and depot_actif.propositions[pid].version_base == version
        ]
        charge = {
            "document": doc.model_dump(),
            "version": ver.model_dump(),
            "analyse": derniere_analyse.model_dump() if derniere_analyse is not None else None,
            "propositions": props_version,
            "exporte_le": horodatage_utc(),
        }
        return Response(
            content=json.dumps(charge, ensure_ascii=False, indent=2).encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers=entetes,
        )

    @app.get("/v1/documents/{doc_id}/propositions", response_model=ReponsePaginee)
    async def lister_propositions(
        doc_id: str,
        request: Request,
        etat: str | None = Query(default=None),
        agent: str | None = Query(default=None),
        groupe_conflit: str | None = Query(default=None),
        version: int | None = Query(default=None, ge=1),
        limite: int | None = Query(default=None),
        curseur: str | None = Query(default=None),
    ) -> ReponsePaginee:
        """Liste les propositions d'un document avec filtres optionnels."""
        _verifier_parametres_requete(
            request,
            {"etat", "agent", "groupe_conflit", "version", "limite", "curseur"},
        )
        _verifier_proprietaire_document(request, doc_id)
        etats_valides = {
            "en_attente", "acceptee", "refusee", "obsolete",
            "appliquee", "ecartee_par_verification",
        }
        if etat is not None and etat not in etats_valides:
            raise ErreurDocAgent("REQUETE_INVALIDE", 400, "Filtre etat invalide.")
        props = [
            depot_actif.propositions[pid]
            for pid in depot_actif.propositions_par_doc.get(doc_id, [])
        ]
        if etat is not None:
            props = [p for p in props if p.etat == etat]
        if agent is not None:
            props = [p for p in props if p.agent_emetteur == agent]
        if groupe_conflit is not None:
            props = [p for p in props if p.groupe_conflit == groupe_conflit]
        if version is not None:
            props = [p for p in props if p.version_base == version]
        cle = ["propositions", doc_id, etat, agent, groupe_conflit, version]
        return _paginer([p.model_dump() for p in props], cle, limite, curseur, configuration)

    @app.get("/v1/propositions/{proposition_id}", response_model=Proposition)
    async def lire_proposition(proposition_id: str, request: Request) -> Proposition:
        """Retourne le detail d'une proposition, ses preuves et son historique."""
        _verifier_parametres_requete(request, set())
        prop = depot_actif.propositions.get(proposition_id)
        if prop is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Proposition introuvable.")
        _verifier_proprietaire_document(request, prop.doc_id)
        return prop

    @app.post("/v1/propositions/{proposition_id}/decision", response_model=Proposition)
    async def decider_proposition(
        proposition_id: str,
        requete: RequeteDecision,
        request: Request,
    ) -> Proposition:
        """Enregistre une decision humaine (accepter, refuser, remettre_en_attente)."""
        prop = depot_actif.propositions.get(proposition_id)
        if prop is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Proposition introuvable.")
        _verifier_proprietaire_document(request, prop.doc_id)
        resultat = appliquer_decision(prop, requete.decision, requete.commentaire)
        if hasattr(depot_actif, "persister"):
            depot_actif.persister()  # type: ignore[attr-defined]
        return resultat

    @app.get("/v1/documents/{doc_id}/groupes-conflit", response_model=ReponsePaginee)
    async def lister_groupes_conflit(
        doc_id: str,
        request: Request,
        limite: int | None = Query(default=None),
        curseur: str | None = Query(default=None),
    ) -> ReponsePaginee:
        """Liste les groupes de conflit d'un document."""
        _verifier_parametres_requete(request, {"limite", "curseur"})
        _verifier_proprietaire_document(request, doc_id)
        groupes = [g.model_dump() for g in depot_actif.groupes_conflit.get(doc_id, [])]
        return _paginer(
            groupes,
            ["groupes_conflit", doc_id],
            limite,
            curseur,
            configuration,
        )

    @app.post("/v1/documents/{doc_id}/applications", response_model=ResultatApplication)
    async def appliquer_propositions_route(
        doc_id: str,
        requete: RequeteApplication,
        request: Request,
    ) -> ResultatApplication:
        """Simule (200) ou applique atomiquement (200 ou 409) des propositions."""
        _verifier_proprietaire_document(request, doc_id)
        resultat = await simuler_ou_appliquer(depot_actif, doc_id, requete, configuration)
        if hasattr(depot_actif, "persister"):
            depot_actif.persister()  # type: ignore[attr-defined]
        return resultat

    @app.post("/v1/documents/{doc_id}/analyses", response_model=Analyse, status_code=202)
    async def creer_analyse(doc_id: str, requete: RequeteAnalyse, request: Request) -> Analyse:
        """Lance l'analyse multi-agents heuristique et construit l'index BM25 (DEC-117)."""
        _verifier_proprietaire_document(request, doc_id)
        resultat = await lancer_analyse(
            depot_actif,
            doc_id,
            requete,
            configuration,
            executeurs_personnalises=app.state.executeurs_agents,
        )
        if hasattr(depot_actif, "persister"):
            depot_actif.persister()  # type: ignore[attr-defined]
        return resultat

    @app.get("/v1/analyses/{analyse_id}", response_model=Analyse)
    async def lire_analyse(analyse_id: str, request: Request) -> Analyse:
        """Retourne l'etat, les taches et les constats d'une analyse."""
        _verifier_parametres_requete(request, set())
        analyse = depot_actif.analyses.get(analyse_id)
        if analyse is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Analyse introuvable.")
        _verifier_proprietaire_document(request, analyse.doc_id)
        return analyse

    @app.post("/v1/analyses/{analyse_id}/annulation", response_model=Analyse)
    async def annuler_analyse_route(analyse_id: str, request: Request) -> Analyse:
        """Annule une analyse active (409 ETAT_INVALIDE si deja terminee)."""
        analyse = depot_actif.analyses.get(analyse_id)
        if analyse is None:
            raise ErreurDocAgent("RESSOURCE_INTROUVABLE", 404, "Analyse introuvable.")
        _verifier_proprietaire_document(request, analyse.doc_id)
        resultat = annuler_analyse(depot_actif, analyse_id)
        if hasattr(depot_actif, "persister"):
            depot_actif.persister()  # type: ignore[attr-defined]
        return resultat

    @app.post("/v1/documents/{doc_id}/recherche", response_model=ResultatRecherche)
    async def rechercher_route(
        doc_id: str,
        requete: RequeteRecherche,
        request: Request,
    ) -> ResultatRecherche:
        """Recherche lexicale BM25 sur une version analysee (409 INDEX_NON_DISPONIBLE sinon)."""
        _verifier_proprietaire_document(request, doc_id)
        return await asyncio.to_thread(
            rechercher_dans_version, depot_actif, doc_id, requete, configuration
        )

    async def _reponse_interface(request: Request) -> HTMLResponse:
        """Sert l'interface et initialise une session visiteur isolee en mode public."""
        nonce_csp: str = secrets.token_urlsafe(16)
        jeton_interface: str = ctx_sec.jeton_session
        jeton_cookie: str = ""
        nouvelle_session: bool = False
        if ctx_sec.mode_public:
            jeton_cookie = request.cookies.get("docagent_session", "")
            session_trouvee = (
                depot_actif.obtenir_session(jeton_cookie) if jeton_cookie else None  # type: ignore[attr-defined]
            )
            if session_trouvee is None:
                maximum = configuration.pipeline.limite_sessions_par_minute
                if not depot_actif.limiter_requete(  # type: ignore[attr-defined]
                    "global-session-create", "creation_session", 60, maximum
                ):
                    raise ErreurDocAgent(
                        "LIMITE_DEBIT",
                        429,
                        "Trop de nouvelles sessions; reessayez plus tard.",
                    )
                jeton_cookie = secrets.token_urlsafe(32)
                jeton_interface = secrets.token_urlsafe(32)
                depot_actif.creer_session(jeton_cookie, jeton_csrf=jeton_interface)  # type: ignore[attr-defined]
                nouvelle_session = True
            else:
                _proprietaire, jeton_interface = session_trouvee
        chemin_index = dossier_frontend / "index.html"
        if chemin_index.is_file():
            html = chemin_index.read_text(encoding="utf-8")
            declaration_jeton = (
                f'<script nonce="{nonce_csp}">const JETON_SESSION = '
                f'{json.dumps(jeton_interface)};</script>'
            )
            html = html.replace("</head>", f"{declaration_jeton}</head>", 1)
        else:
            html = construire_page_html(jeton_interface, nonce_csp=nonce_csp)
        entetes_ui = dict(ENTETES_SECURITE_COMMUNS)
        entetes_ui["Content-Security-Policy"] = construire_csp_interface(nonce_csp)
        reponse = HTMLResponse(content=html, headers=entetes_ui)
        if nouvelle_session:
            reponse.set_cookie(
                "docagent_session",
                jeton_cookie,
                max_age=2_592_000,
                httponly=True,
                secure=ctx_sec.cookie_securise,
                samesite="strict",
                path="/",
            )
        return reponse

    @app.get("/", response_class=HTMLResponse)
    async def servir_interface(request: Request) -> HTMLResponse:
        """Sert l'application frontend sur la meme origine que l'API."""
        return await _reponse_interface(request)

    @app.get("/__docagent_token", response_class=HTMLResponse)
    async def servir_jeton_session(request: Request) -> HTMLResponse:
        """Initialise la session visiteur et expose le jeton CSRF pour un frontend separe."""
        return await _reponse_interface(request)

    async def _servir_route_frontend(chemin: str, request: Request) -> Response:
        """Sert les routes SPA et les fichiers statiques racine du build frontend."""
        racine_frontend = dossier_frontend.resolve()
        chemin_index = (racine_frontend / "index.html").resolve()
        fichier_statique = (racine_frontend / chemin).resolve()
        if (
            fichier_statique != chemin_index
            and racine_frontend in fichier_statique.parents
            and fichier_statique.is_file()
        ):
            return FileResponse(fichier_statique)
        return await _reponse_interface(request)

    return app

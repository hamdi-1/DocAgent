"""Middleware de securite de l'API locale sur 127.0.0.1 (DEC-116)."""

import re
import secrets
from urllib.parse import parse_qs, urlsplit
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from docagent.noyau.configuration import ConfigurationPipeline

NOM_ENTETE_JETON: str = "X-DocAgent-Token"
NOM_ENTETE_CLE_API: str = "X-DocAgent-API-Key"
PROPRIETAIRE_CLE_API: str = "api_key"
METHODES_MODIFIANTES: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CLES_URL_INTERDITES: frozenset[str] = frozenset(
    {
        "token",
        "jeton",
        "x-docagent-token",
        "api_key",
        "apikey",
        "api-key",
        "x-docagent-api-key",
    }
)
MOTIF_ORIGINE_LOCALE_127: re.Pattern[str] = re.compile(
    r"^http://127\.0\.0\.1(?::([1-9]\d{0,4}))?$"
)
CSP_API_JSON: str = "default-src 'none'; frame-ancestors 'none'"

ENTETES_SECURITE_COMMUNS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def construire_csp_interface(nonce: str) -> str:
    """Construit une Content-Security-Policy stricte compatible avec l'UI locale."""
    return (
        "default-src 'none'; "
        f"script-src 'nonce-{nonce}' 'self'; "
        f"style-src 'nonce-{nonce}' 'self'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "base-uri 'none'; "
        "form-action 'none'; "
        "frame-ancestors 'none'"
    )


class ContexteSecuriteLocale:
    """Parametres de securite de la session serveur locale (DEC-116)."""

    def __init__(
        self,
        hote: str = "127.0.0.1",
        port: int = 8000,
        origine_client: str | None = None,
        hotes_autorises_supplementaires: list[str] | None = None,
        mode_public: bool = False,
        origines_autorisees: list[str] | None = None,
        cookie_securise: bool = False,
        cle_api: str | None = None,
    ) -> None:
        """Initialise le mode local historique ou un mode public a origines strictes."""
        if not mode_public and hote != "127.0.0.1":
            raise ValueError("DEC-116 : l'ecoute est limitee exclusivement a 127.0.0.1")
        if port < 1 or port > 65535:
            raise ValueError("DEC-116 : le port d'ecoute doit etre compris entre 1 et 65535")

        origine_effective: str = origine_client or f"http://127.0.0.1:{port}"
        origines = set(origines_autorisees or [origine_effective])
        if mode_public:
            if not origines or "*" in origines:
                raise ValueError("Le mode public exige des origines explicites.")
            if any(urlsplit(o).scheme != "https" or not urlsplit(o).netloc for o in origines):
                raise ValueError("Les origines publiques doivent utiliser HTTPS.")
        elif not MOTIF_ORIGINE_LOCALE_127.match(origine_effective):
            raise ValueError(
                "DEC-116 : l'origine autorisee doit cibler exclusivement http://127.0.0.1"
            )

        self.hote: str = hote
        self.port: int = port
        self.jeton_session: str = secrets.token_urlsafe(32)
        self.origine_autorisee: str = origine_effective
        self.origines_autorisees: set[str] = origines
        self.mode_public: bool = mode_public
        self.cookie_securise: bool = cookie_securise
        cle_api_normalisee: str | None = (
            cle_api.strip() if cle_api and cle_api.strip() else None
        )
        if cle_api_normalisee is not None and (
            not cle_api_normalisee.isascii() or len(cle_api_normalisee) > 512
        ):
            raise ValueError(
                "La cle API doit etre une chaine ASCII d'au plus 512 caracteres."
            )
        self.cle_api: str | None = cle_api_normalisee
        # Coherence stricte 127.0.0.1 : localhost n'est pas autorise par defaut (DEC-116)
        hote_origine: str = origine_effective.removeprefix("http://").lower()
        self.hotes_autorises: set[str] = {
            f"127.0.0.1:{port}",
            "127.0.0.1",
            hote_origine,
        }
        for h in hotes_autorises_supplementaires or []:
            self.hotes_autorises.add(h.strip().lower())
        if mode_public:
            self.hotes_autorises = {
                urlsplit(orig).netloc.lower() for orig in self.origines_autorisees
            } | {h.strip().lower() for h in hotes_autorises_supplementaires or []}


def _reponse_acces_refuse(
    message: str,
    code: str = "ACCES_REFUSE",
    statut_http: int = 403,
) -> JSONResponse:
    """Construit une reponse de securite uniforme sans divulguer de secret."""
    entetes = dict(ENTETES_SECURITE_COMMUNS)
    entetes["Content-Security-Policy"] = CSP_API_JSON
    return JSONResponse(
        status_code=statut_http,
        content={
            "erreur": {
                "code": code,
                "message": message,
                "details": [],
                "requete_id": uuid.uuid4().hex[:12],
            }
        },
        headers=entetes,
    )


def _jeton_valide(jeton_recu: str, jeton_attendu: str) -> bool:
    """Compare un jeton en temps constant sans planter sur caracteres non ASCII."""
    if (
        not jeton_recu
        or not jeton_attendu
        or len(jeton_recu) > 512
        or not jeton_recu.isascii()
        or not jeton_attendu.isascii()
    ):
        return False
    return secrets.compare_digest(
        jeton_recu.encode("ascii"),
        jeton_attendu.encode("ascii"),
    )


def _est_route_api_v1(chemin: str) -> bool:
    """Indique si le chemin cible un endpoint de l'API /v1."""
    return chemin == "/v1" or chemin.startswith("/v1/")


def _est_route_api(chemin: str) -> bool:
    """Indique si le chemin cible l'API /v1 ou une route technique interne."""
    return (
        chemin == "/v1"
        or chemin.startswith("/v1/")
        or chemin == "/__docagent_token"
        or chemin.startswith("/__docagent_token/")
    )


def _est_ressource_statique_publique(chemin: str) -> bool:
    """Indique si le chemin cible un actif statique public en lecture seule."""
    return chemin.startswith("/assets/") or chemin in ("/favicon.svg", "/icons.svg")


class MiddlewareSecuriteLocale(BaseHTTPMiddleware):
    """Applique les controles DEC-116 : Host, Origin, jeton session, CORS et en-tetes."""

    def __init__(
        self,
        app: object,
        contexte: ContexteSecuriteLocale,
        depot: object | None = None,
        limites: ConfigurationPipeline | None = None,
    ) -> None:
        """Associe le middleware au contexte de securite local."""
        super().__init__(app)  # type: ignore[arg-type]
        self._ctx: ContexteSecuriteLocale = contexte
        self._depot: object | None = depot
        self._limites: ConfigurationPipeline | None = limites

    def _verifier_limites_debit(
        self,
        request: Request,
        cle_client: str,
    ) -> JSONResponse | None:
        """Applique les quotas par client et globaux sur les ecritures publiques."""
        if self._depot is None:
            return None
        categorie = "general"
        maximum = (
            self._limites.limite_ecritures_session_par_minute
            if self._limites
            else 90
        )
        fenetre = 60
        categorie_globale: str | None = None
        maximum_global = 0
        fenetre_globale = 86400
        if request.url.path.endswith("/analyses"):
            categorie = "analyses"
            maximum = (
                self._limites.limite_analyses_session_par_jour
                if self._limites
                else 10
            )
            fenetre = 86400
            categorie_globale = "analyses_globales"
            maximum_global = (
                self._limites.limite_analyses_global_par_jour
                if self._limites
                else 100
            )
        elif request.url.path == "/v1/documents":
            categorie = "imports"
            maximum = (
                self._limites.limite_imports_session_par_heure
                if self._limites
                else 10
            )
            fenetre = 3600
            categorie_globale = "imports_globaux"
            maximum_global = (
                self._limites.limite_imports_global_par_jour
                if self._limites
                else 100
            )
        if not self._depot.limiter_requete(  # type: ignore[attr-defined]
            cle_client, categorie, fenetre, maximum
        ):
            return _reponse_acces_refuse(
                "Limite de requetes atteinte; reessayez plus tard.",
                code="LIMITE_DEBIT",
                statut_http=429,
            )
        if categorie_globale and not self._depot.limiter_requete(  # type: ignore[attr-defined]
            "global-requests", categorie_globale, fenetre_globale, maximum_global
        ):
            return _reponse_acces_refuse(
                "Limite globale du service atteinte; reessayez plus tard.",
                code="LIMITE_DEBIT",
                statut_http=429,
            )
        return None

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        """Verifie Host, Origin, absence de jeton en URL et jeton sur ecritures."""
        # 1. Interdiction absolue du jeton dans l'URL
        query_brute: str = request.url.query
        jeton_cookie: str = request.cookies.get("docagent_session", "")
        session_publique: tuple[str, str] | None = (
            self._depot.obtenir_session(jeton_cookie)  # type: ignore[attr-defined]
            if (self._ctx.mode_public and self._depot is not None and jeton_cookie)
            else None
        )
        jetons_confidentiels: list[str] = []
        if self._ctx.mode_public:
            if jeton_cookie:
                jetons_confidentiels.append(jeton_cookie)
            if session_publique is not None and session_publique[1]:
                jetons_confidentiels.append(session_publique[1])
        else:
            jetons_confidentiels.append(self._ctx.jeton_session)
        if self._ctx.cle_api:
            jetons_confidentiels.append(self._ctx.cle_api)
        if any(jeton and jeton in query_brute for jeton in jetons_confidentiels):
            return _reponse_acces_refuse("Transmission du jeton par URL interdite.")
        cles_query = {k.lower() for k in parse_qs(query_brute).keys()}
        if cles_query & CLES_URL_INTERDITES:
            return _reponse_acces_refuse("Parametre de jeton interdit dans l'URL.")

        # 2. Validation stricte de Host (anti DNS rebinding et coherence 127.0.0.1)
        hote_recu: str = request.headers.get("host", "").strip().lower()
        hote_sante_interne = self._ctx.mode_public and request.url.path == "/v1/sante" and hote_recu in {
            "localhost",
            "127.0.0.1",
            f"localhost:{self._ctx.port}",
            f"127.0.0.1:{self._ctx.port}",
        }
        if hote_recu not in self._ctx.hotes_autorises and not hote_sante_interne:
            return _reponse_acces_refuse("En-tete Host non autorise.")

        # 3. Validation stricte de Origin (et Referer de repli sur ecritures)
        origine: str | None = request.headers.get("origin")
        if origine is not None and origine not in self._ctx.origines_autorisees:
            return _reponse_acces_refuse("En-tete Origin non autorise.")

        # 4. Preflight CORS restreint a l'origine exacte du client
        if request.method == "OPTIONS":
            if origine not in self._ctx.origines_autorisees:
                return _reponse_acces_refuse("Origine CORS non autorisee.")
            entetes_opt = dict(ENTETES_SECURITE_COMMUNS)
            entetes_opt.update(
                {
                    "Access-Control-Allow-Origin": origine,
                    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
                    "Access-Control-Allow-Headers": f"Content-Type, {NOM_ENTETE_JETON}",
                    "Vary": "Origin",
                    "Content-Security-Policy": CSP_API_JSON,
                }
            )
            return Response(status_code=204, headers=entetes_opt)

        chemin: str = request.url.path
        est_route_v1: bool = _est_route_api_v1(chemin)
        cle_api_recue: str | None = request.headers.get(NOM_ENTETE_CLE_API)
        authentifie_par_cle_api: bool = False
        if est_route_v1 and self._ctx.cle_api is not None and cle_api_recue is not None:
            if not _jeton_valide(cle_api_recue, self._ctx.cle_api):
                return _reponse_acces_refuse("Cle API invalide.", statut_http=401)
            authentifie_par_cle_api = True

        est_public_sans_session: bool = (
            chemin == "/v1/sante"
            or (
                request.method == "GET"
                and (
                    chemin == "/__docagent_token"
                    or _est_ressource_statique_publique(chemin)
                    or not _est_route_api(chemin)
                )
            )
        )
        if authentifie_par_cle_api:
            request.state.proprietaire_id = PROPRIETAIRE_CLE_API
            if (
                self._ctx.mode_public
                and request.method in METHODES_MODIFIANTES
                and self._depot is not None
                and hasattr(self._depot, "limiter_requete")
            ):
                reponse_limite = self._verifier_limites_debit(request, "api-key-client")
                if reponse_limite is not None:
                    return reponse_limite
        elif self._ctx.mode_public and not est_public_sans_session:
            if session_publique is None:
                return _reponse_acces_refuse("Session absente ou expiree.", statut_http=401)
            proprietaire, jeton_csrf = session_publique
            request.state.proprietaire_id = proprietaire
            if request.method in METHODES_MODIFIANTES:
                jeton_entete = request.headers.get(NOM_ENTETE_JETON, "")
                if not _jeton_valide(jeton_entete, jeton_csrf):
                    return _reponse_acces_refuse("Jeton de session absent ou invalide.", statut_http=401)
            if request.method in METHODES_MODIFIANTES and self._depot is not None:
                reponse_limite = self._verifier_limites_debit(request, jeton_cookie)
                if reponse_limite is not None:
                    return reponse_limite
        elif self._ctx.mode_public and session_publique is not None:
            request.state.proprietaire_id = session_publique[0]
        else:
            request.state.proprietaire_id = "local"

        # 5. Jeton historique requis localement pour les requetes modifiantes.
        if (
            not authentifie_par_cle_api
            and not self._ctx.mode_public
            and request.method in METHODES_MODIFIANTES
        ):
            if origine is None:
                referer: str | None = request.headers.get("referer")
                if referer is not None and not (
                    referer == self._ctx.origine_autorisee
                    or referer.startswith(f"{self._ctx.origine_autorisee}/")
                ):
                    return _reponse_acces_refuse("En-tete Referer non autorise.")
            jeton_recu: str = request.headers.get(NOM_ENTETE_JETON, "")
            if not _jeton_valide(jeton_recu, self._ctx.jeton_session):
                return _reponse_acces_refuse("Jeton de session absent ou invalide.")

        reponse: Response = await call_next(request)
        for nom_ent, val_ent in ENTETES_SECURITE_COMMUNS.items():
            reponse.headers.setdefault(nom_ent, val_ent)
        if "content-security-policy" not in reponse.headers:
            reponse.headers["Content-Security-Policy"] = CSP_API_JSON
        if origine in self._ctx.origines_autorisees:
            reponse.headers["Access-Control-Allow-Origin"] = origine
            reponse.headers["Vary"] = "Origin"
        return reponse

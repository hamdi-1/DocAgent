"""Point d'entree local Uvicorn sur 127.0.0.1 exclusivement (DEC-116)."""

import os
from pathlib import Path
from fastapi import FastAPI
import uvicorn

from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale
from docagent.noyau.configuration import charger_configuration
from docagent.fournisseur.gemini import AdaptateurGemini
from docagent.stockage.sqlite import DepotSQLite


def _dossier_config_par_defaut() -> Path:
    """Resolve le dossier de configuration YAML depuis l'environnement ou la racine du depot."""
    if "DOCAGENT_CONFIG_DIR" in os.environ:
        return Path(os.environ["DOCAGENT_CONFIG_DIR"])
    candidat_cwd = Path.cwd() / "config"
    if candidat_cwd.is_dir():
        return candidat_cwd
    return Path(__file__).resolve().parents[2] / "config"


def construire_application_serveur() -> tuple[FastAPI, str, int]:
    """Construit l'application FastAPI configuree depuis l'environnement."""
    port: int = int(os.environ.get("PORT", os.environ.get("DOCAGENT_PORT", "8000")))
    est_vercel: bool = os.environ.get("VERCEL", "").strip() == "1"
    vercel_env: str = os.environ.get("VERCEL_ENV", "").strip().lower()
    est_vercel_deploye: bool = est_vercel and vercel_env != "development"
    mode_public_brut: str | None = os.environ.get("DOCAGENT_PUBLIC_MODE")
    if mode_public_brut is None:
        mode_public = est_vercel_deploye
    else:
        mode_public = mode_public_brut.lower() == "true"

    origine: str = os.environ.get("DOCAGENT_ORIGINE_CLIENT", f"http://127.0.0.1:{port}")
    origines_publiques = [
        valeur.strip()
        for valeur in os.environ.get("DOCAGENT_ORIGINES_AUTORISEES", "").split(",")
        if valeur.strip()
    ]
    hotes_publics = [
        valeur.strip().lower()
        for valeur in os.environ.get("DOCAGENT_HOTES_AUTORISES", "").split(",")
        if valeur.strip()
    ]
    domaine_railway = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip().lower()
    if mode_public and domaine_railway:
        hotes_publics.append(domaine_railway)
        if not origines_publiques:
            origines_publiques.append(f"https://{domaine_railway}")
    if mode_public and est_vercel:
        for var_domaine in (
            "VERCEL_PROJECT_PRODUCTION_URL",
            "VERCEL_BRANCH_URL",
            "VERCEL_URL",
        ):
            domaine_vercel = (
                os.environ.get(var_domaine, "")
                .strip()
                .lower()
                .removeprefix("https://")
                .removeprefix("http://")
                .rstrip("/")
            )
            if domaine_vercel:
                if domaine_vercel not in hotes_publics:
                    hotes_publics.append(domaine_vercel)
                origine_vercel = f"https://{domaine_vercel}"
                if origine_vercel not in origines_publiques:
                    origines_publiques.append(origine_vercel)

    dossier_config = _dossier_config_par_defaut()
    config = charger_configuration(dossier_config)
    adaptateur_gemini = AdaptateurGemini.depuis_environnement(config)
    gemini_config = config.modeles.fournisseurs.get("gemini")
    if gemini_config is not None:
        gemini_config.actif = adaptateur_gemini is not None
    config.modeles.ordre_repli = (
        ["gemini", "heuristique"] if adaptateur_gemini is not None else ["heuristique"]
    )
    montage_persistant = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    chemin_base_defaut = (
        "/tmp/docagent.sqlite3"
        if est_vercel
        else str(Path(montage_persistant or "data") / "docagent.sqlite3")
    )
    chemin_base = Path(os.environ.get("DOCAGENT_DB_PATH", chemin_base_defaut))
    if mode_public and not est_vercel:
        if not montage_persistant:
            raise RuntimeError(
                "Mode public refuse sans volume Railway persistant (RAILWAY_VOLUME_MOUNT_PATH absent)."
            )
        racine_persistante = Path(montage_persistant).resolve()
        chemin_resolu = chemin_base.resolve()
        if racine_persistante not in chemin_resolu.parents:
            raise RuntimeError(
                "DOCAGENT_DB_PATH doit etre situe dans le volume persistant Railway."
            )
    depot = DepotSQLite(chemin_base)
    cle_api: str | None = os.environ.get("DOCAGENT_API_KEY", "").strip() or None
    if mode_public:
        if not origines_publiques:
            raise RuntimeError(
                "DOCAGENT_ORIGINES_AUTORISEES doit definir une origine HTTPS publique."
            )
        ctx = ContexteSecuriteLocale(
            hote="0.0.0.0",
            port=port,
            origine_client=origines_publiques[0],
            origines_autorisees=origines_publiques,
            hotes_autorises_supplementaires=hotes_publics,
            mode_public=True,
            cookie_securise=True,
            cle_api=cle_api,
        )
        hote_ecoute = "0.0.0.0"
    else:
        hotes_locaux = list(hotes_publics)
        origines_locales: list[str] | None = None
        if est_vercel and vercel_env == "development":
            hotes_locaux.extend(["localhost", "localhost:3000", "127.0.0.1:3000"])
            origines_locales = [origine, "http://localhost:3000", "http://127.0.0.1:3000"]
        ctx = ContexteSecuriteLocale(
            hote="127.0.0.1",
            port=port,
            origine_client=origine,
            origines_autorisees=origines_locales,
            hotes_autorises_supplementaires=hotes_locaux or None,
            cle_api=cle_api,
        )
        hote_ecoute = "127.0.0.1"
    app = creer_application(
        config,
        depot=depot,
        contexte_securite=ctx,
        action_fermeture=(
            adaptateur_gemini.fermer if adaptateur_gemini is not None else None
        ),
    )
    if adaptateur_gemini is not None:
        app.state.executeurs_agents = {
            "editeur": adaptateur_gemini.executer_avec_repli,
            "coherence": adaptateur_gemini.executer_coherence_avec_repli,
            "structurer": adaptateur_gemini.executer_structurer_avec_repli,
            "synthese": adaptateur_gemini.executer_synthese_avec_repli,
        }
    return app, hote_ecoute, port


def lancer_serveur() -> None:
    """Demarre l'API et l'interface locale sur 127.0.0.1."""
    app, hote_ecoute, port = construire_application_serveur()
    uvicorn.run(app, host=hote_ecoute, port=port, proxy_headers=False)


if __name__ == "__main__":
    lancer_serveur()

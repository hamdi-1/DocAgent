"""Point d'entree local Uvicorn sur 127.0.0.1 exclusivement (DEC-116)."""

import os
from pathlib import Path
import uvicorn

from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale
from docagent.noyau.configuration import charger_configuration
from docagent.fournisseur.gemini import AdaptateurGemini
from docagent.stockage.sqlite import DepotSQLite


def lancer_serveur() -> None:
    """Demarre l'API et l'interface locale sur 127.0.0.1."""
    port: int = int(os.environ.get("PORT", os.environ.get("DOCAGENT_PORT", "8000")))
    mode_public: bool = os.environ.get("DOCAGENT_PUBLIC_MODE", "false").lower() == "true"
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
    dossier_config = Path(
        os.environ.get("DOCAGENT_CONFIG_DIR", str(Path.cwd() / "config"))
    )
    config = charger_configuration(dossier_config)
    adaptateur_gemini = AdaptateurGemini.depuis_environnement(config)
    gemini_config = config.modeles.fournisseurs.get("gemini")
    if gemini_config is not None:
        gemini_config.actif = adaptateur_gemini is not None
    config.modeles.ordre_repli = (
        ["gemini", "heuristique"] if adaptateur_gemini is not None else ["heuristique"]
    )
    montage_persistant = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    chemin_base = Path(
        os.environ.get(
            "DOCAGENT_DB_PATH",
            str(Path(montage_persistant or "data") / "docagent.sqlite3"),
        )
    )
    if mode_public:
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
        ctx = ContexteSecuriteLocale(
            hote="127.0.0.1",
            port=port,
            origine_client=origine,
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
    uvicorn.run(app, host=hote_ecoute, port=port, proxy_headers=False)


if __name__ == "__main__":
    lancer_serveur()

"""Tests de persistance durable et d'isolation publique des sessions."""

from pathlib import Path
import asyncio
import json
import re
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest

from docagent.api.application import creer_application
from docagent.api.securite import (
    ContexteSecuriteLocale,
    NOM_ENTETE_CLE_API,
    NOM_ENTETE_JETON,
)
from docagent.noyau.configuration import charger_configuration
from docagent.noyau.schemas import (
    PositionExtrait,
    PositionSource,
    Proposition,
    RequeteApplication,
    Segment,
)
from docagent.fournisseur.gemini import AdaptateurGemini, ErreurFournisseurGemini
from docagent.propositions.service import appliquer_decision, simuler_ou_appliquer
from docagent.recherche.bm25 import IndexBM25
from docagent.stockage.sqlite import DepotSQLite


RACINE = Path(__file__).resolve().parent.parent


def test_rechargement_sqlite_preserve_documents_versions_propositions_et_decisions(
    tmp_path: Path,
) -> None:
    """Verifie qu'un nouveau depot restaure les donnees et l'etat de decision."""
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    configuration = charger_configuration(RACINE / "config")
    from docagent.orchestration.coordinateur import importer_document

    document = importer_document(
        depot,
        "note.md",
        b"# Note\n\nUne phrase a relire.\n",
        configuration,
        proprietaire_id="usr_test",
    )
    segment_cible = depot.segments[(document.doc_id, 1)][0]
    debut_extrait = segment_cible.texte.index("Une phrase")
    proposition = Proposition(
        proposition_id="prop_durable",
        doc_id=document.doc_id,
        version_base=1,
        segment_id=segment_cible.segment_id,
        extrait_original="Une phrase",
        position_extrait=PositionExtrait(
            debut=debut_extrait, fin=debut_extrait + len("Une phrase")
        ),
        texte_propose="Une phrase utile",
        justification="Precisons la phrase.",
        categorie="redaction",
        gravite="mineure",
        portee="textuelle",
        niveau_confiance="moyenne",
        agent_emetteur="editeur",
        mode_traitement="heuristique",
        etat="en_attente",
    )
    depot.propositions[proposition.proposition_id] = proposition
    depot.propositions_par_doc[document.doc_id].append(proposition.proposition_id)
    appliquer_decision(proposition, "accepter", "Validation humaine")
    depot.index_recherche[(document.doc_id, 1)] = IndexBM25(
        depot.segments[(document.doc_id, 1)]
    )
    resultat_application = asyncio.run(
        simuler_ou_appliquer(
            depot,
            document.doc_id,
            RequeteApplication(
                version_attendue=1,
                propositions=[proposition.proposition_id],
                simulation=False,
            ),
            configuration,
        )
    )
    assert resultat_application.nouvelle_version == 2
    depot.persister()

    recharge = DepotSQLite(tmp_path / "docagent.sqlite3")

    assert recharge.documents[document.doc_id].version_courante == 2
    assert recharge.versions[document.doc_id][1].contenu == "# Note\n\nUne phrase a relire.\n"
    assert recharge.versions[document.doc_id][2].contenu != recharge.versions[document.doc_id][1].contenu
    assert recharge.segments[(document.doc_id, 1)]
    assert recharge.propositions["prop_durable"].etat == "appliquee"
    assert any(
        entree.etat == "acceptee"
        and entree.motif.endswith("Validation humaine")
        for entree in recharge.propositions["prop_durable"].historique
    )
    assert recharge.autoriser_document(document.doc_id, "usr_test")
    assert (document.doc_id, 1) in recharge.index_recherche


def test_api_publique_isole_les_sessions_et_refuse_une_ecriture_sans_jeton(
    tmp_path: Path,
) -> None:
    """Verifie les sessions publiques, l'autorisation par proprietaire et le CSRF token."""
    configuration = charger_configuration(RACINE / "config")
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    contexte = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        hotes_autorises_supplementaires=["docagent.example"],
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
    )
    app = creer_application(configuration, depot, contexte)
    client_a = TestClient(app, base_url="https://docagent.example")
    page_a = client_a.get("/")
    jeton_a = re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', page_a.text)
    assert page_a.status_code == 200
    assert jeton_a is not None
    secret_a = json.loads(jeton_a.group(1))

    import_a = client_a.post(
        "/v1/documents",
        files={"fichier": ("note.md", b"# Note\n\nTexte prive.\n", "text/markdown")},
        headers={NOM_ENTETE_JETON: secret_a},
    )
    assert import_a.status_code == 201
    doc_id = import_a.json()["doc_id"]

    client_b = TestClient(app, base_url="https://docagent.example")
    page_b = client_b.get("/")
    jeton_b = re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', page_b.text)
    assert jeton_b is not None
    assert json.loads(jeton_b.group(1)) != secret_a
    assert client_b.get(f"/v1/documents/{doc_id}").status_code == 404
    assert client_b.get("/v1/documents").json()["elements"] == []
    assert client_b.post("/v1/documents", files={"fichier": ("x.md", b"x")}).status_code == 401

    depot_recharge = DepotSQLite(tmp_path / "docagent.sqlite3")
    app_recharge = creer_application(configuration, depot_recharge, contexte)
    client_apres_redemarrage = TestClient(
        app_recharge, base_url="https://docagent.example"
    )
    client_apres_redemarrage.cookies.update(client_a.cookies)
    assert client_apres_redemarrage.get(f"/v1/documents/{doc_id}").status_code == 200


def test_api_publique_limite_la_creation_de_sessions(tmp_path: Path) -> None:
    """Applique le quota global persiste de creation de sessions visiteur."""
    configuration = charger_configuration(RACINE / "config")
    configuration.pipeline.limite_sessions_par_minute = 1
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    contexte = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
    )
    app = creer_application(configuration, depot, contexte)
    client_a = TestClient(app, base_url="https://docagent.example")
    client_b = TestClient(app, base_url="https://docagent.example")

    assert client_a.get("/").status_code == 200
    limite = client_b.get("/")

    assert limite.status_code == 429
    assert limite.json()["erreur"]["code"] == "LIMITE_DEBIT"


def test_service_sert_le_build_frontend_sans_modifier_ses_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Injecte le jeton dans l'index compilé et sert les ressources statiques."""
    configuration = charger_configuration(RACINE / "config")
    dossier_frontend = tmp_path / "frontend" / "dist"
    dossier_assets = dossier_frontend / "assets"
    dossier_assets.mkdir(parents=True)
    (dossier_assets / "app.js").write_text("export const ok = true;", encoding="utf-8")
    (dossier_frontend / "index.html").write_text(
        '<!doctype html><html><head><title>DocAgent</title></head>'
        '<body><script type="module" src="/assets/app.js"></script></body></html>',
        encoding="utf-8",
    )
    monkeypatch.setenv("DOCAGENT_FRONTEND_DIR", str(dossier_frontend))
    contexte = ContexteSecuriteLocale()
    client = TestClient(
        creer_application(configuration, contexte_securite=contexte),
        base_url="http://127.0.0.1:8000",
    )

    page = client.get("/proposals")
    jeton = re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', page.text)

    assert page.status_code == 200
    assert jeton is not None
    assert json.loads(jeton.group(1)) == contexte.jeton_session
    assert client.get("/assets/app.js").text == "export const ok = true;"

    # Le fallback SPA ne doit jamais intercepter ni degrader les routes /v1/*
    rep_v1_get = client.get("/v1/inexistant")
    assert rep_v1_get.status_code == 404
    assert rep_v1_get.json()["erreur"]["code"] == "RESSOURCE_INTROUVABLE"
    rep_v1_post = client.post(
        "/v1/inexistant",
        headers={NOM_ENTETE_JETON: contexte.jeton_session},
    )
    assert rep_v1_post.status_code == 404
    assert rep_v1_post.json()["erreur"]["code"] == "RESSOURCE_INTROUVABLE"


def test_adaptateur_gemini_utilise_bm25_et_refuse_une_citation_inventee(
    tmp_path: Path,
) -> None:
    """Valide la requete structuree et filtre les segments ou extraits inconnus."""
    configuration = charger_configuration(RACINE / "config")
    texte = "Dans le but de livrer le rapport, l'equipe travaille cette semaine."
    segment = Segment(
        segment_id="seg_reel",
        doc_id="doc_gemini",
        version=1,
        ordre=1,
        texte=texte,
        hash_contenu="hash",
        position_source=PositionSource(debut=0, fin=len(texte), paragraphe=1),
    )

    class FauxInteractions:
        """Double local du client Gemini, sans appel reseau ni cle reelle."""

        def create(self, **parametres: Any) -> SimpleNamespace:
            assert parametres["model"] == "modele-test"
            assert parametres["response_format"]["mime_type"] == "application/json"
            assert "seg_reel" in parametres["input"]
            resultat = {
                "propositions": [
                    {
                        "segment_id": "seg_reel",
                        "extrait_original": "Dans le but de livrer",
                        "texte_propose": "Pour livrer",
                        "justification": "La formulation peut etre simplifiee.",
                        "categorie": "redaction",
                        "gravite": "mineure",
                        "niveau_confiance": "elevee",
                        "citations": [
                            {"segment_id": "seg_reel", "extrait": "Dans le but de livrer"},
                            {"segment_id": "seg_invente", "extrait": "un extrait fabrique"},
                        ],
                    }
                ]
            }
            return SimpleNamespace(output_text=json.dumps(resultat))

    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=1.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=SimpleNamespace(interactions=FauxInteractions()),
    )

    with pytest.raises(ErreurFournisseurGemini) as erreur:
        adaptateur.generer_propositions("doc_gemini", 1, [segment], configuration)
    assert erreur.value.code == "CITATIONS_NON_VERIFIEES"


def test_adaptateur_gemini_produit_une_proposition_avec_preuve_reelle(
    tmp_path: Path,
) -> None:
    """Emet une proposition seulement lorsque cible et preuve sont retrouvees."""
    configuration = charger_configuration(RACINE / "config")
    texte = "Dans le but de livrer le rapport, l'equipe travaille cette semaine."
    segment = Segment(
        segment_id="seg_reel",
        doc_id="doc_gemini",
        version=1,
        ordre=1,
        texte=texte,
        hash_contenu="hash",
        position_source=PositionSource(debut=0, fin=len(texte), paragraphe=1),
    )

    class FauxInteractions:
        """Double local renvoyant une citation extraite du contexte recupere."""

        def create(self, **parametres: Any) -> SimpleNamespace:
            resultat = {
                "propositions": [
                    {
                        "segment_id": "seg_reel",
                        "extrait_original": "Dans le but de livrer",
                        "texte_propose": "Pour livrer",
                        "justification": "La formulation peut etre simplifiee.",
                        "categorie": "redaction",
                        "gravite": "mineure",
                        "niveau_confiance": "elevee",
                        "citations": [
                            {"segment_id": "seg_reel", "extrait": "Dans le but de livrer"}
                        ],
                    }
                ]
            }
            return SimpleNamespace(output_text=json.dumps(resultat))

    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=1.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=SimpleNamespace(interactions=FauxInteractions()),
    )

    propositions = adaptateur.generer_propositions(
        "doc_gemini", 1, [segment], configuration
    )

    assert len(propositions) == 1
    assert propositions[0].mode_traitement == "complet"
    assert propositions[0].preuves[0].segment_id == "seg_reel"
    assert propositions[0].preuves[0].extrait in segment.texte


def test_analyse_api_utilise_gemini_avec_contexte_bm25_et_garde_le_contrat() -> None:
    """Parcourt la route d'analyse existante avec un SDK Gemini simule."""
    configuration = charger_configuration(RACINE / "config")

    class FauxInteractions:
        """Double qui reprend un segment de la liste BM25 transmise."""

        def create(self, **parametres: Any) -> SimpleNamespace:
            passages = json.loads(
                parametres["input"].split(
                    "Passages BM25 (JSON, source de verite):\n", maxsplit=1
                )[1]
            )
            segment_id = passages[0]["segment_id"]
            citation = "Dans le but de livrer"
            sortie = {
                "propositions": [
                    {
                        "segment_id": segment_id,
                        "extrait_original": citation,
                        "texte_propose": "Pour livrer",
                        "justification": "La formulation peut etre simplifiee.",
                        "categorie": "redaction",
                        "gravite": "mineure",
                        "niveau_confiance": "elevee",
                        "citations": [
                            {"segment_id": segment_id, "extrait": citation}
                        ],
                    }
                ]
            }
            return SimpleNamespace(output_text=json.dumps(sortie))

    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=1.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=SimpleNamespace(interactions=FauxInteractions()),
    )
    contexte = ContexteSecuriteLocale()
    app = creer_application(configuration, contexte_securite=contexte)
    app.state.executeurs_agents = {"editeur": adaptateur.executer_avec_repli}
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    entetes = {NOM_ENTETE_JETON: contexte.jeton_session}
    import_document = client.post(
        "/v1/documents",
        files={
            "fichier": (
                "rapport.md",
                b"Dans le but de livrer le rapport, l'equipe travaille cette semaine.",
                "text/markdown",
            )
        },
        headers=entetes,
    )
    assert import_document.status_code == 201
    doc_id = import_document.json()["doc_id"]

    analyse = client.post(
        f"/v1/documents/{doc_id}/analyses",
        json={"version": 1},
        headers=entetes,
    )

    assert analyse.status_code == 202
    assert analyse.json()["mode_traitement"] == "complet"
    tache_editeur = next(t for t in analyse.json()["taches"] if t["nom"] == "editeur")
    assert tache_editeur["mode_traitement"] == "complet"
    propositions = client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
    gemini = next(p for p in propositions if p["agent_emetteur"] == "editeur_gemini")
    assert gemini["preuves"][0]["segment_id"] == gemini["segment_id"]


def test_adaptateur_gemini_replie_sur_heuristiques_sans_fuite_fournisseur(
    tmp_path: Path,
) -> None:
    """Convertit un echec SDK en mode heuristique sans exposer le message brut."""
    configuration = charger_configuration(RACINE / "config")
    texte = "Au jour d'aujourd'hui, le rapport est pret."
    segment = Segment(
        segment_id="seg_repli",
        doc_id="doc_repli",
        version=1,
        ordre=1,
        texte=texte,
        hash_contenu="hash",
        position_source=PositionSource(debut=0, fin=len(texte), paragraphe=1),
    )

    class FauxInteractions:
        """Double local simulant une indisponibilite de l'API Gemini."""

        def create(self, **parametres: Any) -> SimpleNamespace:
            raise RuntimeError("texte prive de fournisseur")

    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=1.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=SimpleNamespace(interactions=FauxInteractions()),
    )

    resultat = adaptateur.executer_avec_repli(
        "doc_repli", 1, [segment], configuration
    )

    assert resultat.mode_traitement == "heuristique"
    assert resultat.code_degradation == "FOURNISSEUR_INDISPONIBLE"
    assert all(proposition.mode_traitement == "heuristique" for proposition in resultat.propositions)


def test_sdk_gemini_officiel_sinitialise_sans_appel_reseau() -> None:
    """Verifie la construction reelle du client SDK et sa fermeture propre."""
    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=1.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
    )
    adaptateur.fermer()


def test_limiter_requete_conserve_les_quotas_des_autres_categories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le nettoyage d'une fenetre courte ne doit jamais purger d'autres categories."""
    monkeypatch.setattr("docagent.stockage.sqlite.time.time", lambda: 1_700_005_000.0)
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")

    assert depot.limiter_requete("sess_1", "analyses", 86400, 1) is True
    assert depot.limiter_requete("sess_1", "imports", 3600, 1) is True
    assert depot.limiter_requete("sess_1", "general", 60, 10) is True

    assert depot.limiter_requete("sess_1", "analyses", 86400, 1) is False
    assert depot.limiter_requete("sess_1", "imports", 3600, 1) is False


def test_depot_sqlite_ferme_les_connexions_et_protege_la_persistance_concurrente(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifie la fermeture explicite des connexions et la securite concurrente."""
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor

    compteur = {"ouvertes": 0, "fermees": 0}
    connect_original = sqlite3.connect

    class ConnexionSuivie(sqlite3.Connection):
        """Sous-classe SQLite minimale pour compter les fermetures de connexion."""

        def close(self) -> None:
            compteur["fermees"] += 1
            super().close()

    def connect_espion(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        compteur["ouvertes"] += 1
        kwargs["factory"] = ConnexionSuivie
        return connect_original(*args, **kwargs)

    monkeypatch.setattr("docagent.stockage.sqlite.sqlite3.connect", connect_espion)

    configuration = charger_configuration(RACINE / "config")
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    from docagent.orchestration.coordinateur import importer_document

    doc = importer_document(
        depot,
        "concurrence.md",
        b"# Test\n\nContenu concurrent.\n",
        configuration,
        proprietaire_id="usr_conc",
    )
    depot.persister()
    assert compteur["ouvertes"] > 0
    assert compteur["fermees"] == compteur["ouvertes"]

    def travailleur(index: int) -> None:
        for _ in range(5):
            depot.persister()
            depot.limiter_requete(f"sess_{index}", "general", 60, 100)

    with ThreadPoolExecutor(max_workers=6) as pool:
        futurs = [pool.submit(travailleur, i) for i in range(6)]
        for futur in futurs:
            futur.result()

    assert compteur["fermees"] == compteur["ouvertes"]
    recharge = DepotSQLite(tmp_path / "docagent.sqlite3")
    assert doc.doc_id in recharge.documents


def test_api_publique_initialise_session_sur_route_spa_et_separe_cookie_et_csrf(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Initialise la session sur deep-link SPA et separe strictement cookie et jeton CSRF."""
    configuration = charger_configuration(RACINE / "config")
    configuration.pipeline.limite_sessions_par_minute = 2
    dossier_frontend = tmp_path / "frontend" / "dist"
    dossier_frontend.mkdir(parents=True)
    (dossier_frontend / "index.html").write_text(
        "<!doctype html><html><head><title>DocAgent</title></head><body></body></html>",
        encoding="utf-8",
    )
    monkeypatch.setenv("DOCAGENT_FRONTEND_DIR", str(dossier_frontend))

    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    contexte = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        hotes_autorises_supplementaires=["docagent.example"],
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
    )
    app = creer_application(configuration, depot, contexte)
    client = TestClient(app, base_url="https://docagent.example")

    page_spa = client.get("/proposals")
    assert page_spa.status_code == 200
    cookie_session = client.cookies.get("docagent_session")
    assert cookie_session
    match_csrf = re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', page_spa.text)
    assert match_csrf is not None
    jeton_csrf = json.loads(match_csrf.group(1))
    assert jeton_csrf != cookie_session
    assert cookie_session not in page_spa.text

    # Rejet si le cookie est rejoue comme jeton CSRF
    refus_cookie_en_csrf = client.post(
        "/v1/documents",
        files={"fichier": ("note.md", b"# Note\n\nContenu.\n", "text/markdown")},
        headers={NOM_ENTETE_JETON: cookie_session},
    )
    assert refus_cookie_en_csrf.status_code == 401

    # Rejet si le jeton CSRF est utilise comme cookie de session
    client_faux_cookie = TestClient(app, base_url="https://docagent.example")
    client_faux_cookie.cookies.set("docagent_session", jeton_csrf)
    assert client_faux_cookie.get("/v1/documents").status_code == 401

    # Succes avec cookie de session + jeton CSRF distinct
    ok_import = client.post(
        "/v1/documents",
        files={"fichier": ("note.md", b"# Note\n\nContenu.\n", "text/markdown")},
        headers={NOM_ENTETE_JETON: jeton_csrf},
    )
    assert ok_import.status_code == 201
    doc_id = ok_import.json()["doc_id"]

    # Apres redemarrage, meme cookie + meme jeton CSRF restent valides
    depot_recharge = DepotSQLite(tmp_path / "docagent.sqlite3")
    app_recharge = creer_application(configuration, depot_recharge, contexte)
    client_recharge = TestClient(app_recharge, base_url="https://docagent.example")
    client_recharge.cookies.set("docagent_session", cookie_session)
    assert client_recharge.get(f"/v1/documents/{doc_id}").status_code == 200
    ok_apres_redemarrage = client_recharge.post(
        f"/v1/documents/{doc_id}/analyses",
        json={"version": 1},
        headers={NOM_ENTETE_JETON: jeton_csrf},
    )
    assert ok_apres_redemarrage.status_code == 202

    # La limite de creation de sessions s'applique aussi sur les routes SPA
    client_2 = TestClient(app, base_url="https://docagent.example")
    assert client_2.get("/analysis").status_code == 200
    client_3 = TestClient(app, base_url="https://docagent.example")
    limite = client_3.get("/proposals")
    assert limite.status_code == 429
    assert limite.json()["erreur"]["code"] == "LIMITE_DEBIT"


def test_route_index_html_injecte_jeton_csp_et_cookie_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /index.html ne doit jamais servir le fichier brut sans jeton ni CSP UI."""
    configuration = charger_configuration(RACINE / "config")
    dossier_frontend = tmp_path / "frontend" / "dist"
    dossier_frontend.mkdir(parents=True)
    (dossier_frontend / "index.html").write_text(
        "<!doctype html><html><head><title>DocAgent</title></head><body></body></html>",
        encoding="utf-8",
    )
    (dossier_frontend / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    monkeypatch.setenv("DOCAGENT_FRONTEND_DIR", str(dossier_frontend))

    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    contexte = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        hotes_autorises_supplementaires=["docagent.example"],
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
    )
    app = creer_application(configuration, depot, contexte)
    client = TestClient(app, base_url="https://docagent.example")

    rep_index = client.get("/index.html")
    assert rep_index.status_code == 200
    assert client.cookies.get("docagent_session")
    assert re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', rep_index.text)
    assert "script-src 'nonce-" in rep_index.headers.get("content-security-policy", "")
    assert client.get("/favicon.svg").status_code == 200


def test_gemini_coherence_structure_et_synthese_avec_verifications() -> None:
    """Verifie coherence, structuration et synthese Gemini avec citations reelles."""
    configuration = charger_configuration(RACINE / "config")

    class FauxInteractionsComplet:
        """Double local couvrant editeur, coherence, structurer et synthese."""

        def create(self, **parametres: Any) -> SimpleNamespace:
            texte_entree = str(parametres["input"])
            passages = json.loads(
                texte_entree.split(
                    "Passages BM25 (JSON, source de verite):\n", maxsplit=1
                )[1].split("\nConstats releves (JSON):\n", maxsplit=1)[0]
            )
            seg0 = passages[0]["segment_id"]
            if "Redige en francais une synthese" in texte_entree:
                return SimpleNamespace(
                    output_text=json.dumps(
                        {"synthese": "Synthese IA : le projet presente un ecart de calendrier et manque de responsable."}
                    )
                )
            if "Verifie la coherence globale" in texte_entree:
                return SimpleNamespace(
                    output_text=json.dumps(
                        {
                            "constats": [
                                {
                                    "description": "Responsable de livraison non precise dans le document.",
                                    "citations": [
                                        {
                                            "segment_id": seg0,
                                            "extrait": "livraison prevue en mars",
                                        }
                                    ],
                                }
                            ],
                            "propositions": [],
                        }
                    )
                )
            if "Analyse l'organisation des passages" in texte_entree:
                return SimpleNamespace(
                    output_text=json.dumps(
                        {
                            "propositions": [
                                {
                                    "operation": "ajout_section",
                                    "segments_cibles": [seg0],
                                    "chemin_section_cible": ["Calendrier"],
                                    "apercu_structure": "## Calendrier\n...",
                                    "texte_propose": "Regrouper les dates dans une section Calendrier.",
                                    "justification": "Le texte brut melange objectifs et jalons sans titre.",
                                    "gravite": "mineure",
                                    "niveau_confiance": "moyenne",
                                    "citations": [
                                        {
                                            "segment_id": seg0,
                                            "extrait": "livraison prevue en mars",
                                        }
                                    ],
                                }
                            ]
                        }
                    )
                )
            return SimpleNamespace(output_text=json.dumps({"propositions": []}))

    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=2.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=SimpleNamespace(interactions=FauxInteractionsComplet()),
    )
    contexte = ContexteSecuriteLocale()
    app = creer_application(configuration, contexte_securite=contexte)
    app.state.executeurs_agents = {
        "editeur": adaptateur.executer_avec_repli,
        "coherence": adaptateur.executer_coherence_avec_repli,
        "structurer": adaptateur.executer_structurer_avec_repli,
        "synthese": adaptateur.generer_synthese,
    }
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    entetes = {NOM_ENTETE_JETON: contexte.jeton_session}

    imp = client.post(
        "/v1/documents",
        files={
            "fichier": (
                "brut.txt",
                "Projet Alpha : livraison prevue en mars 2026 pour un budget de 10 000 euros.\n".encode(
                    "utf-8"
                ),
                "text/plain",
            )
        },
        headers=entetes,
    )
    assert imp.status_code == 201
    doc_id = imp.json()["doc_id"]

    ana = client.post(
        f"/v1/documents/{doc_id}/analyses",
        json={"version": 1},
        headers=entetes,
    )
    assert ana.status_code == 202
    corps = ana.json()
    assert corps["mode_traitement"] == "complet"
    assert corps["synthese"].startswith("Synthese IA :")
    assert any(c["agent_emetteur"] == "coherence_gemini" for c in corps["constats"])

    props = client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
    assert any(
        p["agent_emetteur"] == "structurer_gemini"
        and p["portee"] == "structurelle"
        and p["detail_structurel"]["operation"] == "ajout_section"
        for p in props
    )


def test_repli_heuristique_synthese_coherence_et_structure() -> None:
    """En cas d'indisponibilite Gemini, tous les agents et la synthese basculent proprement."""
    configuration = charger_configuration(RACINE / "config")

    class FauxInteractionsErreur:
        """Simule une indisponibilite du fournisseur."""

        def create(self, **parametres: Any) -> SimpleNamespace:
            raise RuntimeError("Service indisponible")

    adaptateur = AdaptateurGemini(
        cle_api="cle-de-test-non-reelle",
        modele="modele-test",
        delai_max_secondes=1.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=SimpleNamespace(interactions=FauxInteractionsErreur()),
    )
    contexte = ContexteSecuriteLocale()
    app = creer_application(configuration, contexte_securite=contexte)
    app.state.executeurs_agents = {
        "editeur": adaptateur.executer_avec_repli,
        "coherence": adaptateur.executer_coherence_avec_repli,
        "structurer": adaptateur.executer_structurer_avec_repli,
        "synthese": adaptateur.generer_synthese,
    }
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    entetes = {NOM_ENTETE_JETON: contexte.jeton_session}

    imp = client.post(
        "/v1/documents",
        files={
            "fichier": (
                "note.md",
                "# Budget\n\nDans le but de livrer, le budget est de 1000 euros.\n\nLe cout est de 2000 euros.\n".encode(
                    "utf-8"
                ),
                "text/markdown",
            )
        },
        headers=entetes,
    )
    doc_id = imp.json()["doc_id"]

    ana = client.post(
        f"/v1/documents/{doc_id}/analyses",
        json={"version": 1},
        headers=entetes,
    )
    assert ana.status_code == 202
    corps = ana.json()
    assert corps["mode_traitement"] == "heuristique"
    assert corps["synthese"] and "mode heuristique" in corps["synthese"]
    assert len(corps["constats"]) >= 1


def test_export_version_md_txt_json_et_securite(tmp_path: Path) -> None:
    """Verifie l'export md/txt/json, la validation de format et l'isolation de session."""
    configuration = charger_configuration(RACINE / "config")
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    contexte = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        hotes_autorises_supplementaires=["docagent.example"],
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
    )
    app = creer_application(configuration, depot, contexte)
    client_a = TestClient(app, base_url="https://docagent.example")
    page_a = client_a.get("/")
    jeton_a = json.loads(
        re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', page_a.text).group(1)  # type: ignore[union-attr]
    )

    contenu = "# Rapport\n\nDans le but de conclure, le budget est de 1500 euros.\n"
    imp = client_a.post(
        "/v1/documents",
        files={"fichier": ("rapport.md", contenu.encode("utf-8"), "text/markdown")},
        headers={NOM_ENTETE_JETON: jeton_a},
    )
    assert imp.status_code == 201
    doc_id = imp.json()["doc_id"]

    assert (
        client_a.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 1},
            headers={NOM_ENTETE_JETON: jeton_a},
        ).status_code
        == 202
    )

    exp_md = client_a.get(f"/v1/documents/{doc_id}/versions/1/export?format=md")
    assert exp_md.status_code == 200
    assert exp_md.text == contenu
    assert f'filename="{doc_id}_v1.md"' in exp_md.headers.get("content-disposition", "")

    exp_txt = client_a.get(f"/v1/documents/{doc_id}/versions/1/export?format=txt")
    assert exp_txt.status_code == 200
    assert exp_txt.text == contenu

    exp_json = client_a.get(f"/v1/documents/{doc_id}/versions/1/export?format=json")
    assert exp_json.status_code == 200
    rapport = exp_json.json()
    assert rapport["document"]["doc_id"] == doc_id
    assert rapport["version"]["version"] == 1
    assert rapport["analyse"]["synthese"]
    assert len(rapport["propositions"]) >= 1

    assert (
        client_a.get(f"/v1/documents/{doc_id}/versions/1/export?format=pdf").status_code
        == 400
    )
    assert (
        client_a.get(f"/v1/documents/{doc_id}/versions/9/export?format=md").status_code
        == 404
    )

    # Isolation d'une autre session sur l'export
    client_b = TestClient(app, base_url="https://docagent.example")
    assert client_b.get("/").status_code == 200
    assert (
        client_b.get(f"/v1/documents/{doc_id}/versions/1/export?format=json").status_code
        == 404
    )


def test_lancer_serveur_demarre_et_ferme_proprement_adaptateur_gemini(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifie le demarrage via lifespan et la fermeture propre de l'adaptateur Gemini."""
    from docagent import serveur

    appels_fermeture: list[bool] = []
    client_fictif = SimpleNamespace(close=lambda: appels_fermeture.append(True))
    configuration = charger_configuration(RACINE / "config")
    adaptateur = AdaptateurGemini(
        cle_api="cle-test-locale",
        modele="gemini-test",
        delai_max_secondes=5.0,
        nombre_max_sources=4,
        nombre_max_propositions=4,
        client=client_fictif,
    )
    app_capturee: list[Any] = []

    def faux_uvicorn_run(app: Any, **_kwargs: Any) -> None:
        """Capture l'application FastAPI sans ouvrir de socket reseau."""
        app_capturee.append(app)

    monkeypatch.setenv("DOCAGENT_CONFIG_DIR", str(RACINE / "config"))
    monkeypatch.setenv("DOCAGENT_DB_PATH", str(tmp_path / "docagent.sqlite3"))
    monkeypatch.setenv("DOCAGENT_PUBLIC_MODE", "false")
    monkeypatch.setenv("PORT", "8000")
    monkeypatch.setattr(
        serveur.AdaptateurGemini,
        "depuis_environnement",
        classmethod(lambda cls, _cfg: adaptateur),
    )
    monkeypatch.setattr(serveur.uvicorn, "run", faux_uvicorn_run)

    serveur.lancer_serveur()

    assert len(app_capturee) == 1
    assert app_capturee[0].state.executeurs_agents is not None
    with TestClient(app_capturee[0], base_url="http://127.0.0.1:8000") as client:
        reponse = client.get("/v1/sante")
        assert reponse.status_code == 200
        assert "complet" in reponse.json()["modes_disponibles"]
    assert appels_fermeture == [True]


def test_api_key_backend_a_backend_mode_public_et_isolation_session(
    tmp_path: Path,
) -> None:
    """Verifie l'acces /v1 par API Key, les rejets, l'isolation et la compatibilite session+CSRF."""
    configuration = charger_configuration(RACINE / "config")
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")
    fausse_cle_api = "docagent-test-api-key-0123456789"
    contexte = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        hotes_autorises_supplementaires=["docagent.example"],
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
        cle_api=fausse_cle_api,
    )
    app = creer_application(configuration, depot, contexte)
    client_backend = TestClient(app, base_url="https://docagent.example")
    entetes_api = {NOM_ENTETE_CLE_API: fausse_cle_api}

    # Sans cle ni session -> 401
    assert client_backend.get("/v1/documents").status_code == 401
    assert (
        client_backend.post(
            "/v1/documents",
            files={"fichier": ("note.md", b"# Note\n\nTexte.\n", "text/markdown")},
        ).status_code
        == 401
    )

    # Cle invalide ou vide -> 401
    assert (
        client_backend.get(
            "/v1/documents", headers={NOM_ENTETE_CLE_API: "mauvaise-cle"}
        ).status_code
        == 401
    )
    assert (
        client_backend.get(
            "/v1/documents", headers={NOM_ENTETE_CLE_API: ""}
        ).status_code
        == 401
    )

    # Transmission en URL interdite -> 403
    assert (
        client_backend.get(f"/v1/sante?api_key={fausse_cle_api}").status_code == 403
    )
    assert (
        client_backend.get(f"/v1/sante?param={fausse_cle_api}").status_code == 403
    )

    # Acces backend valide sans cookie ni CSRF
    rep_import = client_backend.post(
        "/v1/documents",
        files={"fichier": ("ext.md", b"# Externe\n\nContenu backend.\n", "text/markdown")},
        headers=entetes_api,
    )
    assert rep_import.status_code == 201
    doc_api_id = rep_import.json()["doc_id"]
    assert client_backend.get(f"/v1/documents/{doc_api_id}", headers=entetes_api).status_code == 200
    assert (
        client_backend.post(
            f"/v1/documents/{doc_api_id}/analyses",
            json={"version": 1},
            headers=entetes_api,
        ).status_code
        == 202
    )

    # Compatibilite session navigateur + CSRF et absence de fuite de la cle API
    client_web = TestClient(app, base_url="https://docagent.example")
    page = client_web.get("/")
    assert page.status_code == 200
    assert fausse_cle_api not in page.text
    assert fausse_cle_api not in client_web.get("/v1/sante").text
    jeton_csrf = json.loads(
        re.search(r'const JETON_SESSION = ("(?:\\.|[^"\\])*")', page.text).group(1)  # type: ignore[union-attr]
    )
    rep_web = client_web.post(
        "/v1/documents",
        files={"fichier": ("web.md", b"# Web\n\nContenu navigateur.\n", "text/markdown")},
        headers={NOM_ENTETE_JETON: jeton_csrf},
    )
    assert rep_web.status_code == 201
    doc_web_id = rep_web.json()["doc_id"]

    # Isolation mutuelle : session web <-> backend API Key
    assert client_web.get(f"/v1/documents/{doc_api_id}").status_code == 404
    assert client_backend.get(f"/v1/documents/{doc_web_id}", headers=entetes_api).status_code == 404

    # Non-contournement mutuel entre les deux modes
    assert (
        client_web.post(
            "/v1/documents",
            files={"fichier": ("x.md", b"# X\n", "text/markdown")},
            headers={NOM_ENTETE_JETON: fausse_cle_api},
        ).status_code
        == 401
    )
    assert (
        client_web.get(
            f"/v1/documents/{doc_web_id}",
            headers={NOM_ENTETE_CLE_API: "mauvaise-cle"},
        ).status_code
        == 401
    )
    assert (
        client_backend.get(
            "/v1/documents",
            headers={NOM_ENTETE_CLE_API: jeton_csrf},
        ).status_code
        == 401
    )

    # La cle API est masquee par le filtre de journalisation
    import logging

    record = logging.LogRecord(
        "docagent.api",
        logging.INFO,
        __file__,
        1,
        f"test {fausse_cle_api}",
        (),
        None,
    )
    app.state.filtre_secrets.filter(record)
    assert fausse_cle_api not in str(record.msg)

    # Suppression via API Key
    assert (
        client_backend.delete(f"/v1/documents/{doc_api_id}", headers=entetes_api).status_code
        == 204
    )


def test_api_key_desactivee_par_defaut_et_mode_local(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sans DOCAGENT_API_KEY, le comportement reste inchange ; en mode local, la cle active fonctionne."""
    configuration = charger_configuration(RACINE / "config")
    depot = DepotSQLite(tmp_path / "docagent.sqlite3")

    # 1. Mode public sans cle configuree : X-DocAgent-API-Key n'autorise rien
    ctx_sans_cle = ContexteSecuriteLocale(
        hote="0.0.0.0",
        port=443,
        origine_client="https://docagent.example",
        hotes_autorises_supplementaires=["docagent.example"],
        mode_public=True,
        origines_autorisees=["https://docagent.example"],
        cookie_securise=True,
    )
    client_public = TestClient(
        creer_application(configuration, depot, ctx_sans_cle),
        base_url="https://docagent.example",
    )
    assert (
        client_public.get(
            "/v1/documents", headers={NOM_ENTETE_CLE_API: "cle-quelconque"}
        ).status_code
        == 401
    )

    # 2. Mode local avec cle configuree : backend-to-backend fonctionne sans X-DocAgent-Token
    fausse_cle = "local-test-api-key-987654"
    ctx_local = ContexteSecuriteLocale(cle_api=fausse_cle)
    client_local = TestClient(
        creer_application(configuration, contexte_securite=ctx_local),
        base_url="http://127.0.0.1:8000",
    )
    rep_ok = client_local.post(
        "/v1/documents",
        files={"fichier": ("loc.md", b"# Local\n\nTexte.\n", "text/markdown")},
        headers={NOM_ENTETE_CLE_API: fausse_cle},
    )
    assert rep_ok.status_code == 201
    assert (
        client_local.get(
            "/v1/documents", headers={NOM_ENTETE_CLE_API: "cle-invalide"}
        ).status_code
        == 401
    )
    # Le mode local historique par X-DocAgent-Token reste intact
    assert (
        client_local.post(
            "/v1/documents",
            files={"fichier": ("tok.md", b"# Local\n\nTexte.\n", "text/markdown")},
            headers={NOM_ENTETE_JETON: ctx_local.jeton_session},
        ).status_code
        == 201
    )
    assert (
        client_local.post(
            "/v1/documents",
            files={"fichier": ("non.md", b"# Non\n", "text/markdown")},
        ).status_code
        == 403
    )

    # 3. serveur.lancer_serveur lit DOCAGENT_API_KEY depuis l'environnement
    from docagent import serveur

    app_capturee: list[Any] = []
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("DOCAGENT_CONFIG_DIR", str(RACINE / "config"))
    monkeypatch.setenv("DOCAGENT_DB_PATH", str(tmp_path / "srv.sqlite3"))
    monkeypatch.setenv("DOCAGENT_PUBLIC_MODE", "false")
    monkeypatch.setenv("DOCAGENT_API_KEY", fausse_cle)
    monkeypatch.setenv("PORT", "8000")
    monkeypatch.setattr(serveur.uvicorn, "run", lambda app, **_kw: app_capturee.append(app))
    serveur.lancer_serveur()
    assert app_capturee[0].state.securite.cle_api == fausse_cle





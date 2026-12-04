"""Tests deterministes du Lot B : deduplication, pagination, erreurs API, async et bornes."""

import asyncio
import base64
import json
from pathlib import Path
import threading
import time
import unittest

from fastapi.testclient import TestClient
import httpx

from docagent.api.application import creer_application, encoder_curseur_pagination
from docagent.api.securite import ContexteSecuriteLocale, NOM_ENTETE_JETON
from docagent.noyau.configuration import charger_configuration
from docagent.noyau.schemas import (
    EntreeHistorique,
    PositionExtrait,
    Preuve,
    Proposition,
    RequeteAnalyse,
    horodatage_utc,
)
from docagent.orchestration.coordinateur import importer_document, lancer_analyse
from docagent.propositions.service import dedupliquer_propositions
from docagent.stockage.memoire import DepotMemoire

DOSSIER_CONFIG = Path(__file__).resolve().parent.parent / "config"


def _creer_proposition_test(
    prop_id: str,
    doc_id: str,
    segment_id: str,
    debut: int = 0,
    fin: int = 5,
    extrait: str = "le le",
    propose: str = "le",
    agent: str = "editeur",
    categorie: str = "repetition",
    etat: str = "en_attente",
    preuves: list[Preuve] | None = None,
) -> Proposition:
    """Fabrique une proposition textuelle synthetique pour les tests."""
    return Proposition(
        proposition_id=prop_id,
        doc_id=doc_id,
        version_base=1,
        segment_id=segment_id,
        extrait_original=extrait,
        position_extrait=PositionExtrait(debut=debut, fin=fin),
        texte_propose=propose,
        justification="Justification de test.",
        categorie=categorie,
        gravite="mineure",
        portee="textuelle",
        preuves=preuves or [],
        niveau_confiance="moyenne",
        agent_emetteur=agent,
        mode_traitement="heuristique",
        etat=etat,  # type: ignore[arg-type]
        historique=[
            EntreeHistorique(
                etat=etat,
                motif="emission_test",
                horodatage=horodatage_utc(),
                acteur="agent",
            )
        ],
    )


class TestLotB(unittest.TestCase):
    """Couvre B1 (deduplication), B2 (pagination), B3 (erreurs), B4 (async), B5 (bornes)."""

    def setUp(self) -> None:
        """Initialise une instance propre de l'application pour chaque test."""
        self.config = charger_configuration(DOSSIER_CONFIG)
        self.depot = DepotMemoire()
        self.ctx = ContexteSecuriteLocale(hote="127.0.0.1", port=8000)
        self.app = creer_application(self.config, self.depot, self.ctx)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8000")
        self.entetes = {NOM_ENTETE_JETON: self.ctx.jeton_session}

    def _importer_texte(self, nom: str, texte: str) -> str:
        """Importe un document texte et retourne son doc_id."""
        rep = self.client.post(
            "/v1/documents",
            files={"fichier": (nom, texte.encode("utf-8"), "text/markdown")},
            headers=self.entetes,
        )
        self.assertEqual(rep.status_code, 201)
        return str(rep.json()["doc_id"])

    # --- B1 : Deduplication et conservation des etats / references ---

    def test_b1_deduplication_identiques_et_proches_differentes(self) -> None:
        """Deux propositions identiques sont dedupliquees ; deux proches restent distinctes."""
        preuve_a = Preuve(
            segment_id="seg_1",
            extrait="extrait preuve",
            rang_dense=None,
            rang_lexical=1,
            score_fusion=1.25,
        )
        p1 = _creer_proposition_test("p_1", "doc_1", "seg_1", preuves=[preuve_a])
        p1_bis = _creer_proposition_test("p_2", "doc_1", "seg_1")
        # Proches mais differentes : autre position, autre texte propose, autre agent
        p_autre_pos = _creer_proposition_test("p_3", "doc_1", "seg_1", debut=20, fin=25)
        p_autre_txt = _creer_proposition_test("p_4", "doc_1", "seg_1", propose="un")
        p_autre_agent = _creer_proposition_test("p_5", "doc_1", "seg_1", agent="coherence")

        retenues, remappage = dedupliquer_propositions(
            [p1, p1_bis, p_autre_pos, p_autre_txt, p_autre_agent]
        )
        ids_retenus = [p.proposition_id for p in retenues]
        self.assertEqual(ids_retenus, ["p_1", "p_3", "p_4", "p_5"])
        self.assertEqual(remappage["p_2"], "p_1")
        self.assertEqual(len(retenues[0].preuves), 1)
        self.assertEqual(retenues[0].preuves[0].segment_id, "seg_1")

    def test_b1_analyse_repetee_conserve_etats_preuves_et_references(self) -> None:
        """Une seconde analyse ne cree aucun doublon et preserve decisions et references."""
        texte = (
            "# Synthese\n\n"
            "Au jour d'aujourd'hui, le le budget 2025 s'eleve a 1000 euros.\n\n"
            "Dans le but de livrer en 2026, le montant annonce est de 1500 euros.\n"
        )
        doc_id = self._importer_texte("synthese.md", texte)

        ana1 = self.client.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 1},
            headers=self.entetes,
        ).json()
        props_avant = self.client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
        nb_initial = len(props_avant)
        self.assertGreaterEqual(nb_initial, 3)
        self.assertEqual(ana1["propositions_emises"], nb_initial)

        # L'utilisateur accepte la premiere et refuse la deuxieme
        id_acceptee = props_avant[0]["proposition_id"]
        id_refusee = props_avant[1]["proposition_id"]
        self.assertEqual(
            self.client.post(
                f"/v1/propositions/{id_acceptee}/decision",
                json={"decision": "accepter"},
                headers=self.entetes,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/v1/propositions/{id_refusee}/decision",
                json={"decision": "refuser"},
                headers=self.entetes,
            ).status_code,
            200,
        )

        # Relance de l'analyse sur la meme version 1
        rep_ana2 = self.client.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 1},
            headers=self.entetes,
        )
        self.assertEqual(rep_ana2.status_code, 202)
        ana2 = rep_ana2.json()
        self.assertEqual(ana2["propositions_emises"], 0)

        props_apres = self.client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
        self.assertEqual(len(props_apres), nb_initial)
        par_id = {p["proposition_id"]: p for p in props_apres}
        self.assertEqual(par_id[id_acceptee]["etat"], "acceptee")
        self.assertEqual(par_id[id_refusee]["etat"], "refusee")

        # Les constats de la 2e analyse pointent vers les proposition_id existants
        for constat in ana2["constats"]:
            for pid_lie in constat["propositions_liees"]:
                self.assertIn(pid_lie, par_id)

        # Conservation de la proposition de coherence et de ses preuves
        prop_coh = next(p for p in props_apres if p["agent_emetteur"] == "coherence")
        self.assertGreaterEqual(len(prop_coh["preuves"]), 1)

    # --- B2 : Pagination robuste et identifiants avec ':' ---

    def test_b2_pagination_complete_et_identifiants_avec_deux_points(self) -> None:
        """La pagination gere les identifiants contenant ':' sans perte ni doublon."""
        doc_id_colons = "doc:equipe:alpha:2026"
        doc_base = self._importer_texte("base.md", "# Titre\n\nParagraphe un.\n\nParagraphe deux.\n")
        # Renommage en memoire sous un identifiant contenant plusieurs ':'
        doc_obj = self.depot.documents.pop(doc_base)
        doc_obj.doc_id = doc_id_colons
        self.depot.documents[doc_id_colons] = doc_obj
        ver_obj = self.depot.versions.pop(doc_base)[1]
        ver_obj.doc_id = doc_id_colons
        self.depot.versions[doc_id_colons] = {1: ver_obj}
        segs = self.depot.segments.pop((doc_base, 1))
        for s in segs:
            s.doc_id = doc_id_colons
        self.depot.segments[(doc_id_colons, 1)] = segs
        self.depot.propositions_par_doc[doc_id_colons] = []
        self.depot.groupes_conflit[doc_id_colons] = []

        # Ajout de 7 propositions avec agent et groupe contenant ':'
        for idx in range(7):
            prop = _creer_proposition_test(
                f"prop:test:{idx}",
                doc_id_colons,
                segs[0].segment_id,
                debut=idx,
                fin=idx + 2,
                propose=f"remp_{idx}",
                agent="agent:editeur:fr",
            )
            prop.groupe_conflit = "grp:lot:b"
            self.depot.propositions[prop.proposition_id] = prop
            self.depot.propositions_par_doc[doc_id_colons].append(prop.proposition_id)

        vus: list[str] = []
        curseur: str | None = None
        pages_lues = 0
        while True:
            params: dict[str, str | int] = {
                "limite": 3,
                "agent": "agent:editeur:fr",
                "groupe_conflit": "grp:lot:b",
            }
            if curseur is not None:
                params["curseur"] = curseur
            rep = self.client.get(
                f"/v1/documents/{doc_id_colons}/propositions",
                params=params,
            )
            self.assertEqual(rep.status_code, 200)
            corps = rep.json()
            pages_lues += 1
            ids_page = [el["proposition_id"] for el in corps["elements"]]
            vus.extend(ids_page)
            curseur = corps["suivant"]
            if curseur is None:
                break

        self.assertEqual(pages_lues, 3)  # 3 + 3 + 1 = 7
        self.assertEqual(vus, [f"prop:test:{i}" for i in range(7)])
        self.assertEqual(len(set(vus)), 7)

        # Verification egalement sur /segments avec limite=1
        r_seg1 = self.client.get(
            f"/v1/documents/{doc_id_colons}/versions/1/segments",
            params={"limite": 1},
        )
        self.assertEqual(r_seg1.status_code, 200)
        self.assertIsNotNone(r_seg1.json()["suivant"])
        r_seg2 = self.client.get(
            f"/v1/documents/{doc_id_colons}/versions/1/segments",
            params={"limite": 1, "curseur": r_seg1.json()["suivant"]},
        )
        self.assertEqual(r_seg2.status_code, 200)
        self.assertIsNone(r_seg2.json()["suivant"])
        self.assertNotEqual(
            r_seg1.json()["elements"][0]["segment_id"],
            r_seg2.json()["elements"][0]["segment_id"],
        )

    def test_b2_rejet_curseurs_invalides_modifies_ou_malformes(self) -> None:
        """Tout curseur invalide, tronque, modifie ou hors contexte renvoie 400 CURSEUR_INVALIDE."""
        doc_id = self._importer_texte("curseur.md", "# A\n\nUn.\n\nDeux.\n\nTrois.\n")
        r_p1 = self.client.get(
            f"/v1/documents/{doc_id}/versions/1/segments", params={"limite": 1}
        )
        curseur_valide: str = r_p1.json()["suivant"]

        # Alteration d'un caractere du curseur
        dernier = "A" if curseur_valide[-2] != "A" else "B"
        curseur_modifie = curseur_valide[:-2] + dernier + curseur_valide[-1]

        # Curseur JSON valide mais index booleen ou hors bornes
        faux_bool = base64.urlsafe_b64encode(
            json.dumps({"ctx": ["segments", doc_id, 1], "idx": True}).encode("utf-8")
        ).decode("ascii")
        hors_bornes = encoder_curseur_pagination(["segments", doc_id, 1], 999)
        autre_ressource = encoder_curseur_pagination(["documents"], 1)

        for mauvais in ("", "!!!non-base64!!!", "abc", curseur_modifie, faux_bool, hors_bornes, autre_ressource):
            rep = self.client.get(
                f"/v1/documents/{doc_id}/versions/1/segments",
                params={"limite": 1, "curseur": mauvais},
            )
            self.assertEqual(rep.status_code, 400, msg=f"Echec pour curseur={mauvais!r}")
            self.assertEqual(rep.json()["erreur"]["code"], "CURSEUR_INVALIDE")

    # --- B3 : Uniformite des erreurs HTTP et absence de fuite interne ---

    def test_b3_uniformite_erreurs_400_404_405_409_500(self) -> None:
        """Les erreurs 400, 404, 405, 409 et 500 respectent le contrat sans fuite interne."""
        def verifier_enveloppe_erreur(rep: httpx.Response, statut: int, code_attendu: str) -> None:
            self.assertEqual(rep.status_code, statut)
            corps = rep.json()
            self.assertIn("erreur", corps)
            err = corps["erreur"]
            self.assertEqual(err["code"], code_attendu)
            self.assertIsInstance(err["message"], str)
            self.assertIsInstance(err["details"], list)
            self.assertTrue(err["requete_id"])
            self.assertEqual(rep.headers.get("x-content-type-options"), "nosniff")

        # 404 route inconnue + 404 ressource inconnue
        verifier_enveloppe_erreur(
            self.client.get("/v1/route-inexistante"), 404, "RESSOURCE_INTROUVABLE"
        )
        verifier_enveloppe_erreur(
            self.client.get("/v1/documents/doc_inconnu"), 404, "RESSOURCE_INTROUVABLE"
        )

        # 405 methode non autorisee (avec jeton valide pour franchir DEC-116)
        verifier_enveloppe_erreur(
            self.client.delete("/v1/sante", headers=self.entetes),
            405,
            "METHODE_NON_AUTORISEE",
        )
        verifier_enveloppe_erreur(
            self.client.post("/v1/sante", headers=self.entetes),
            405,
            "METHODE_NON_AUTORISEE",
        )

        # 400 parametre inconnu et champ JSON inconnu
        verifier_enveloppe_erreur(
            self.client.get("/v1/documents?inconnu=1"),
            400,
            "REQUETE_INVALIDE",
        )
        doc_id = self._importer_texte("err.md", "# T\n\nContenu test.\n")
        verifier_enveloppe_erreur(
            self.client.post(
                f"/v1/documents/{doc_id}/analyses",
                json={"version": 1, "champ_interdit": True},
                headers=self.entetes,
            ),
            400,
            "REQUETE_INVALIDE",
        )

        # 409 index non disponible
        verifier_enveloppe_erreur(
            self.client.post(
                f"/v1/documents/{doc_id}/recherche",
                json={"requete": "contenu"},
                headers=self.entetes,
            ),
            409,
            "INDEX_NON_DISPONIBLE",
        )

        # 500 erreur interne sans exposition de trace ni secret
        fausse_cle_500 = "sk-" + "ABCDEF1234567890"

        @self.app.get("/v1/_test_erreur_500")
        async def _route_boom() -> dict[str, str]:
            raise RuntimeError(f"Trace interne C:/secret/chemin {fausse_cle_500}")

        client_sans_raise = TestClient(
            self.app,
            base_url="http://127.0.0.1:8000",
            raise_server_exceptions=False,
        )
        rep_500 = client_sans_raise.get("/v1/_test_erreur_500")
        verifier_enveloppe_erreur(rep_500, 500, "ERREUR_INTERNE")
        self.assertNotIn("RuntimeError", rep_500.text)
        self.assertNotIn("C:/secret", rep_500.text)
        self.assertNotIn("sk-" + "ABCDEF", rep_500.text)

    # --- B4 : Asynchronisme, reactivite Event Loop, timeouts, erreurs et annulation ---

    def test_b4_reactivite_event_loop_pendant_agent_lent(self) -> None:
        """L'Event Loop repond rapidement a /v1/sante pendant qu'un agent lent tourne."""
        doc_id = self._importer_texte("lent.md", "# Titre\n\nTexte de test.\n")
        entree_agent = threading.Event()

        def agent_lent(
            d_id: str,
            ver: int,
            segs: list[object],
            cfg: object,
            annulation: threading.Event | None = None,
        ) -> list[Proposition]:
            entree_agent.set()
            time.sleep(0.25)
            return []

        self.app.state.executeurs_agents = {"editeur": agent_lent}

        async def scenario() -> tuple[float, int, int]:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as ac:
                tache_ana = asyncio.create_task(
                    ac.post(
                        f"/v1/documents/{doc_id}/analyses",
                        json={"version": 1},
                        headers=self.entetes,
                    )
                )
                while not entree_agent.is_set():
                    await asyncio.sleep(0.005)
                t0 = time.perf_counter()
                rep_sante = await ac.get("/v1/sante")
                latence_sante = time.perf_counter() - t0
                rep_ana = await tache_ana
                return latence_sante, rep_sante.status_code, rep_ana.status_code

        latence, code_sante, code_ana = asyncio.run(scenario())
        self.assertEqual(code_sante, 200)
        self.assertEqual(code_ana, 202)
        self.assertLess(latence, 0.15)

    def test_b4_depassement_delai_et_exception_agent_et_annulation(self) -> None:
        """Verifie le timeout reel, l'isolation d'erreur d'un agent et l'annulation."""
        doc_timeout = importer_document(
            self.depot,
            "timeout.md",
            b"# Titre\n\nAu jour d'aujourd'hui, texte.\n",
            self.config,
        )

        # 1. Depassement du delai sur un agent synchrone bloquant
        cfg_courte = self.config.model_copy(deep=True)
        cfg_courte.pipeline.duree_max_analyse_secondes = 0.05
        signal_recu = threading.Event()

        def agent_trop_long(
            d_id: str,
            ver: int,
            segs: list[object],
            cfg: object,
            annulation: threading.Event | None = None,
        ) -> list[Proposition]:
            debut = time.monotonic()
            while time.monotonic() - debut < 0.4:
                if annulation is not None and annulation.is_set():
                    signal_recu.set()
                    break
                time.sleep(0.01)
            return []

        t0 = time.perf_counter()
        ana_timeout = asyncio.run(
            lancer_analyse(
                self.depot,
                doc_timeout.doc_id,
                RequeteAnalyse(version=1),
                cfg_courte,
                executeurs_personnalises={"structurer": agent_trop_long},
            )
        )
        duree = time.perf_counter() - t0
        self.assertLess(duree, 0.25)
        self.assertIn("duree", ana_timeout.bornes_atteintes)
        self.assertEqual(ana_timeout.etat, "terminee_avec_erreurs_partielles")
        signal_recu.wait(timeout=0.2)
        self.assertTrue(signal_recu.is_set())

        # 2. Exception dans un agent sans invalider les autres (document dedie)
        doc_err = importer_document(
            self.depot,
            "erreur_agent.md",
            b"# Titre\n\nAu jour d'aujourd'hui, texte.\n",
            self.config,
        )

        def agent_en_panne(*_args: object, **_kwargs: object) -> list[Proposition]:
            raise ValueError("Panne simulee de l'agent structurer")

        ana_partielle = asyncio.run(
            lancer_analyse(
                self.depot,
                doc_err.doc_id,
                RequeteAnalyse(version=1),
                self.config,
                executeurs_personnalises={"structurer": agent_en_panne},
            )
        )
        self.assertEqual(ana_partielle.etat, "terminee_avec_erreurs_partielles")
        etats_taches = {t.nom: t.etat for t in ana_partielle.taches}
        self.assertEqual(etats_taches["structurer"], "echec")
        self.assertEqual(etats_taches["editeur"], "terminee")
        self.assertEqual(etats_taches["verificateur"], "terminee")
        self.assertGreaterEqual(ana_partielle.propositions_emises, 1)

        # 2b. Echec d'indexation -> coherence marquee en echec DEPENDANCE_ECHOUEE sans crash
        doc_idx_err = importer_document(
            self.depot,
            "erreur_idx.md",
            b"# Titre\n\nDans le but de tester.\n",
            self.config,
        )

        def indexation_en_panne(*_args: object, **_kwargs: object) -> object:
            raise RuntimeError("Panne indexation")

        ana_idx = asyncio.run(
            lancer_analyse(
                self.depot,
                doc_idx_err.doc_id,
                RequeteAnalyse(version=1),
                self.config,
                executeurs_personnalises={"indexation": indexation_en_panne},
            )
        )
        self.assertEqual(ana_idx.etat, "terminee_avec_erreurs_partielles")
        taches_idx = {t.nom: t for t in ana_idx.taches}
        self.assertEqual(taches_idx["indexation"].etat, "echec")
        self.assertEqual(taches_idx["coherence"].etat, "echec")
        assert taches_idx["coherence"].erreur is not None
        self.assertEqual(taches_idx["coherence"].erreur["code"], "DEPENDANCE_ECHOUEE")

        # 3. Annulation explicite pendant une analyse en cours
        doc_annul = importer_document(
            self.depot,
            "annulation.md",
            b"# Titre\n\nTexte annulable.\n",
            self.config,
        )
        demarre = threading.Event()

        def agent_annulable(
            d_id: str,
            ver: int,
            segs: list[object],
            cfg: object,
            annulation: threading.Event | None = None,
        ) -> list[Proposition]:
            demarre.set()
            for _ in range(50):
                if annulation is not None and annulation.is_set():
                    return []
                time.sleep(0.01)
            return []

        self.app.state.executeurs_agents = {"editeur": agent_annulable}

        async def scenario_annulation() -> tuple[dict[str, object], dict[str, object]]:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as ac:
                tache = asyncio.create_task(
                    ac.post(
                        f"/v1/documents/{doc_annul.doc_id}/analyses",
                        json={"version": 1},
                        headers=self.entetes,
                    )
                )
                while not demarre.is_set():
                    await asyncio.sleep(0.005)
                id_en_cours = next(
                    aid
                    for aid in self.depot.analyses_par_doc[doc_annul.doc_id]
                    if self.depot.analyses[aid].etat == "en_cours"
                )
                rep_annul = await ac.post(
                    f"/v1/analyses/{id_en_cours}/annulation",
                    headers=self.entetes,
                )
                rep_finale = await tache
                return rep_annul.json(), rep_finale.json()

        corps_annul, corps_final = asyncio.run(scenario_annulation())
        self.assertEqual(corps_annul["etat"], "annulee")
        self.assertEqual(corps_final["etat"], "annulee")

    # --- B5 : Limites et validation stricte des entrees ---

    def test_b5_limites_taille_encodage_vide_extensions_et_malformes(self) -> None:
        """Verifie toutes les bornes d'import et l'absence de 500 sur entrees malformees."""
        cfg_petite = self.config.model_copy(deep=True)
        cfg_petite.pipeline.taille_max_fichier_octets = 64
        app_petite = creer_application(cfg_petite, DepotMemoire(), self.ctx)
        client_petit = TestClient(app_petite, base_url="http://127.0.0.1:8000")

        # 1. Document vide (0 octet et espaces seuls)
        for contenu_vide in (b"", b"   \n\t  "):
            rep_vide = client_petit.post(
                "/v1/documents",
                files={"fichier": ("vide.txt", contenu_vide, "text/plain")},
                headers=self.entetes,
            )
            self.assertEqual(rep_vide.status_code, 422)
            self.assertEqual(rep_vide.json()["erreur"]["code"], "FICHIER_MALFORME")

        # 2. Document exactement a la limite autorisee (64 octets)
        exact_64 = b"A" * 64
        rep_exact = client_petit.post(
            "/v1/documents",
            files={"fichier": ("exact.txt", exact_64, "text/plain")},
            headers=self.entetes,
        )
        self.assertEqual(rep_exact.status_code, 201)

        # 3. Document depassant la limite d'un seul octet (65 octets, meme avec octets invalides)
        trop_grand = (b"A" * 64) + b"\xff"
        rep_grand = client_petit.post(
            "/v1/documents",
            files={"fichier": ("grand.txt", trop_grand, "text/plain")},
            headers=self.entetes,
        )
        self.assertEqual(rep_grand.status_code, 413)
        self.assertEqual(rep_grand.json()["erreur"]["code"], "FICHIER_TROP_GRAND")

        # 4. Encodages invalides et octets nuls
        for octets_invalides in (b"Texte latin1 \xe9\xe0", b"\xc3", b"abc\x00def"):
            rep_enc = client_petit.post(
                "/v1/documents",
                files={"fichier": ("bad.md", octets_invalides, "text/markdown")},
                headers=self.entetes,
            )
            self.assertEqual(rep_enc.status_code, 422)
            self.assertEqual(rep_enc.json()["erreur"]["code"], "FICHIER_MALFORME")

        # 5. Extensions interdites (rejetees avant meme le controle de taille)
        for nom_interdit in ("archive.zip", "doc.docx", "sans_extension"):
            rep_ext = client_petit.post(
                "/v1/documents",
                files={"fichier": (nom_interdit, b"X" * 500, "application/octet-stream")},
                headers=self.entetes,
            )
            self.assertEqual(rep_ext.status_code, 415)
            self.assertEqual(rep_ext.json()["erreur"]["code"], "FORMAT_NON_SUPPORTE")

        # 6. Corps JSON malforme et non UTF-8 -> 400 REQUETE_INVALIDE (jamais 500)
        doc_id = rep_exact.json()["doc_id"]
        for brut in (b"{json_casse", b"\xff\xfe\x00\x00"):
            rep_mal = client_petit.post(
                f"/v1/documents/{doc_id}/recherche",
                content=brut,
                headers={**self.entetes, "Content-Type": "application/json"},
            )
            self.assertEqual(rep_mal.status_code, 400)
            self.assertEqual(rep_mal.json()["erreur"]["code"], "REQUETE_INVALIDE")


if __name__ == "__main__":
    unittest.main()

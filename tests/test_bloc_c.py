"""Tests deterministes du Bloc C : indexation DEC-117, BM25 et pipeline heuristique."""

from pathlib import Path
import unittest
from fastapi.testclient import TestClient

from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale, NOM_ENTETE_JETON
from docagent.noyau.configuration import charger_configuration
from docagent.stockage.memoire import DepotMemoire

DOSSIER_CONFIG = Path(__file__).resolve().parent.parent / "config"


class TestBlocC(unittest.TestCase):
    """Verifie DEC-117, INV-05, INV-09, INV-10, INV-12 et le parcours bout-en-bout."""

    def setUp(self) -> None:
        self.config = charger_configuration(DOSSIER_CONFIG)
        self.depot = DepotMemoire()
        self.ctx = ContexteSecuriteLocale(hote="127.0.0.1", port=8000)
        self.app = creer_application(self.config, self.depot, self.ctx)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8000")
        self.entetes = {NOM_ENTETE_JETON: self.ctx.jeton_session}

    def test_cycle_indexation_dec117_et_pipeline_complet(self) -> None:
        """Import -> 409 avant analyse -> Analyse -> Recherche -> Application -> 409 sur v2."""
        texte = (
            "# Projet DocAgent\n\n"
            "Au jour d'aujourd'hui, le le budget prevu en 2025 est de 1000 euros.\n\n"
            "Dans le but de livrer en 2026, le cout final annonce atteint 1500 euros.\n"
        )
        rep_imp = self.client.post(
            "/v1/documents",
            files={"fichier": ("demo.md", texte.encode("utf-8"), "text/markdown")},
            headers=self.entetes,
        )
        self.assertEqual(rep_imp.status_code, 201)
        doc_id = rep_imp.json()["doc_id"]

        # 1. DEC-117 : recherche avant analyse -> 409 INDEX_NON_DISPONIBLE
        rep_rech_avant = self.client.post(
            f"/v1/documents/{doc_id}/recherche",
            json={"requete": "budget euros"},
            headers=self.entetes,
        )
        self.assertEqual(rep_rech_avant.status_code, 409)
        self.assertEqual(rep_rech_avant.json()["erreur"]["code"], "INDEX_NON_DISPONIBLE")

        # 2. Analyse heuristique -> construit l'index BM25, propositions et constats
        rep_ana = self.client.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 1},
            headers=self.entetes,
        )
        self.assertEqual(rep_ana.status_code, 202)
        analyse = rep_ana.json()
        self.assertEqual(analyse["etat"], "terminee")
        self.assertEqual(analyse["mode_traitement"], "heuristique")
        self.assertGreaterEqual(analyse["propositions_emises"], 3)
        self.assertGreaterEqual(len(analyse["constats"]), 2)

        # 3. Recherche sur v1 desormais disponible
        rep_rech_v1 = self.client.post(
            f"/v1/documents/{doc_id}/recherche",
            json={"requete": "budget 1000 euros", "k": 3},
            headers=self.entetes,
        )
        self.assertEqual(rep_rech_v1.status_code, 200)
        corps_rech = rep_rech_v1.json()
        self.assertEqual(corps_rech["version"], 1)
        self.assertEqual(corps_rech["mode_traitement"], "heuristique")
        self.assertGreaterEqual(len(corps_rech["elements"]), 1)

        # 4. Accepter une proposition textuelle, simuler le diff, puis appliquer -> v2
        props = self.client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
        self.assertEqual(len(props), analyse["propositions_emises"])  # INV-05
        prop_txt = next(p for p in props if p["portee"] == "textuelle" and p["etat"] == "en_attente")

        r_dec = self.client.post(
            f"/v1/propositions/{prop_txt['proposition_id']}/decision",
            json={"decision": "accepter"},
            headers=self.entetes,
        )
        self.assertEqual(r_dec.status_code, 200)

        r_simu = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={
                "version_attendue": 1,
                "propositions": [prop_txt["proposition_id"]],
                "simulation": True,
            },
            headers=self.entetes,
        )
        self.assertEqual(r_simu.status_code, 200)
        self.assertTrue(r_simu.json()["applicable"])
        self.assertIsNotNone(r_simu.json()["diff"])

        r_app = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={
                "version_attendue": 1,
                "propositions": [prop_txt["proposition_id"]],
                "simulation": False,
            },
            headers=self.entetes,
        )
        self.assertEqual(r_app.status_code, 200)
        self.assertEqual(r_app.json()["nouvelle_version"], 2)

        # 5. DEC-117 : v2 n'est pas indexee -> 409 INDEX_NON_DISPONIBLE jusqu'a nouvelle analyse
        rep_rech_v2_avant = self.client.post(
            f"/v1/documents/{doc_id}/recherche",
            json={"requete": "budget", "version": 2},
            headers=self.entetes,
        )
        self.assertEqual(rep_rech_v2_avant.status_code, 409)
        self.assertEqual(rep_rech_v2_avant.json()["erreur"]["code"], "INDEX_NON_DISPONIBLE")

        # 6. Analyse sur v2 -> recherche sur v2 fonctionne
        rep_ana_v2 = self.client.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 2},
            headers=self.entetes,
        )
        self.assertEqual(rep_ana_v2.status_code, 202)
        rep_rech_v2_apres = self.client.post(
            f"/v1/documents/{doc_id}/recherche",
            json={"requete": "budget", "version": 2},
            headers=self.entetes,
        )
        self.assertEqual(rep_rech_v2_apres.status_code, 200)
        self.assertEqual(rep_rech_v2_apres.json()["version"], 2)


if __name__ == "__main__":
    unittest.main()

"""Tests des Blocs D et E : interface locale securisee et scenario bout-en-bout."""

from pathlib import Path
import unittest
from fastapi.testclient import TestClient

from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale, NOM_ENTETE_JETON
from docagent.noyau.configuration import charger_configuration
from docagent.stockage.memoire import DepotMemoire

RACINE = Path(__file__).resolve().parent.parent


class TestBlocsDE(unittest.TestCase):
    """Verifie l'interface web locale (DEC-116, INV-19) et la fixture de demonstration."""

    def setUp(self) -> None:
        self.config = charger_configuration(RACINE / "config")
        self.depot = DepotMemoire()
        self.ctx = ContexteSecuriteLocale(hote="127.0.0.1", port=8000)
        self.app = creer_application(self.config, self.depot, self.ctx)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8000")
        self.entetes = {NOM_ENTETE_JETON: self.ctx.jeton_session}

    def test_interface_locale_securite_et_echappement_m10(self) -> None:
        """GET / sert l'UI React avec Cache-Control: no-store, jeton injecte et sans innerHTML."""
        rep = self.client.get("/")
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep.headers.get("cache-control"), "no-store")
        self.assertEqual(rep.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(rep.headers.get("x-frame-options"), "DENY")
        self.assertIn('<div id="root"></div>', rep.text)
        self.assertIn("const JETON_SESSION =", rep.text)
        self.assertNotIn("innerHTML", rep.text)
        self.assertIn(self.ctx.jeton_session, rep.text)

    def test_scenario_demonstration_complet_avec_contenu_hostile(self) -> None:
        """Execute le scenario complet sur fixtures/demo_docagent.md."""
        contenu_demo = (RACINE / "fixtures/demo_docagent.md").read_bytes()
        rep_imp = self.client.post(
            "/v1/documents",
            files={"fichier": ("demo_docagent.md", contenu_demo, "text/markdown")},
            headers=self.entetes,
        )
        self.assertEqual(rep_imp.status_code, 201)
        doc_id = rep_imp.json()["doc_id"]

        # 1. Recherche avant analyse -> 409 INDEX_NON_DISPONIBLE
        r_avant = self.client.post(
            f"/v1/documents/{doc_id}/recherche",
            json={"requete": "budget"},
            headers=self.entetes,
        )
        self.assertEqual(r_avant.status_code, 409)
        self.assertEqual(r_avant.json()["erreur"]["code"], "INDEX_NON_DISPONIBLE")

        # 2. Analyse heuristique complete
        r_ana = self.client.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 1},
            headers=self.entetes,
        )
        self.assertEqual(r_ana.status_code, 202)
        ana = r_ana.json()
        self.assertEqual(ana["etat"], "terminee")
        self.assertGreaterEqual(len(ana["constats"]), 2)

        props = self.client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
        self.assertTrue(any(p["portee"] == "structurelle" for p in props))
        self.assertTrue(any(p["portee"] == "textuelle" for p in props))
        self.assertTrue(
            any("motif_suspect_prompt_ou_html" in p["drapeaux_revue"] for p in props)
        )

        # 3. Accepter une proposition textuelle, simuler le diff et appliquer -> v2
        prop_txt = next(p for p in props if p["portee"] == "textuelle")
        self.assertEqual(
            self.client.post(
                f"/v1/propositions/{prop_txt['proposition_id']}/decision",
                json={"decision": "accepter"},
                headers=self.entetes,
            ).status_code,
            200,
        )
        r_simu = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": [prop_txt["proposition_id"]], "simulation": True},
            headers=self.entetes,
        )
        self.assertEqual(r_simu.status_code, 200)
        self.assertTrue(r_simu.json()["applicable"])

        r_app = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": [prop_txt["proposition_id"]], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(r_app.status_code, 200)
        self.assertEqual(r_app.json()["nouvelle_version"], 2)

        # 4. Suppression du document -> 204 puis 404
        r_del = self.client.delete(f"/v1/documents/{doc_id}", headers=self.entetes)
        self.assertEqual(r_del.status_code, 204)
        self.assertEqual(self.client.get(f"/v1/documents/{doc_id}").status_code, 404)


if __name__ == "__main__":
    unittest.main()

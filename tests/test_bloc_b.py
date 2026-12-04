"""Tests deterministes du Bloc B : ingestion, segmentation, propositions et application."""

from pathlib import Path
import unittest
from fastapi.testclient import TestClient

from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale, NOM_ENTETE_JETON
from docagent.noyau.configuration import charger_configuration
from docagent.noyau.schemas import (
    DetailStructurel,
    EntreeHistorique,
    PositionExtrait,
    Proposition,
    horodatage_utc,
)
from docagent.propositions.service import detecter_groupes_conflit
from docagent.stockage.memoire import DepotMemoire

DOSSIER_CONFIG = Path(__file__).resolve().parent.parent / "config"


class TestBlocB(unittest.TestCase):
    """Verifie INV-01 a INV-08, INV-10, INV-20 et DEC-118."""

    def setUp(self) -> None:
        self.config = charger_configuration(DOSSIER_CONFIG)
        self.depot = DepotMemoire()
        self.ctx = ContexteSecuriteLocale(hote="127.0.0.1", port=8000)
        self.app = creer_application(self.config, self.depot, self.ctx)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8000")
        self.entetes = {NOM_ENTETE_JETON: self.ctx.jeton_session}

    def _importer(self, nom: str, texte: str) -> dict:
        rep = self.client.post(
            "/v1/documents",
            files={"fichier": (nom, texte.encode("utf-8"), "text/markdown")},
            headers=self.entetes,
        )
        self.assertEqual(rep.status_code, 201)
        return rep.json()

    def _ajouter_proposition(self, prop: Proposition) -> None:
        self.depot.propositions[prop.proposition_id] = prop
        self.depot.propositions_par_doc[prop.doc_id].append(prop.proposition_id)

    def test_import_formats_et_normalisation_nfc(self) -> None:
        """Import MD valide + rejet PDF (reporte) + signalement bidi (INV-20)."""
        rep_pdf = self.client.post(
            "/v1/documents",
            files={"fichier": ("doc.pdf", b"%PDF-1.4", "application/pdf")},
            headers=self.entetes,
        )
        self.assertEqual(rep_pdf.status_code, 415)
        self.assertEqual(rep_pdf.json()["erreur"]["code"], "FORMAT_NON_SUPPORTE")

        texte_nfd = "# Titre\n\nL'e\u0301tude \u202econtient un texte."
        doc = self._importer("test.md", texte_nfd)
        self.assertEqual(doc["titre"], "Titre")
        self.assertIn("caracteres_bidi_detectes", doc["avertissements"])

        segs = self.client.get(f"/v1/documents/{doc['doc_id']}/versions/1/segments").json()
        self.assertEqual(len(segs["elements"]), 1)
        self.assertIn("L'\u00e9tude", segs["elements"][0]["texte"])

    def test_cycle_complet_transitions_dec118_et_application_atomique(self) -> None:
        """Verifie DEC-118, INV-01..08, INV-10, simulation 200 vs application 409."""
        doc = self._importer(
            "rapport.md",
            "# Intro\n\nLe budget initial est de 100 euros.\n\nLe calendrier reste fixe.\n",
        )
        doc_id = doc["doc_id"]
        segs = self.client.get(f"/v1/documents/{doc_id}/versions/1/segments").json()["elements"]
        seg1, seg2 = segs[0], segs[1]

        p1 = Proposition(
            proposition_id="prop_1",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg1["segment_id"],
            extrait_original="100 euros",
            position_extrait=PositionExtrait(debut=25, fin=34),
            texte_propose="120 euros",
            justification="Correction chiffre.",
            categorie="coherence_chiffre",
            gravite="majeure",
            portee="textuelle",
            niveau_confiance="moyenne",
            agent_emetteur="coherence",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="emission", horodatage=horodatage_utc(), acteur="agent")],
        )
        p2 = Proposition(
            proposition_id="prop_2",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg1["segment_id"],
            extrait_original="est de 100 euros",
            position_extrait=PositionExtrait(debut=18, fin=34),
            texte_propose="s'eleve a 150 euros",
            justification="Autre reformulation.",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="faible",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="emission", horodatage=horodatage_utc(), acteur="agent")],
        )
        p3 = Proposition(
            proposition_id="prop_3",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg2["segment_id"],
            extrait_original="reste fixe",
            position_extrait=PositionExtrait(debut=14, fin=24),
            texte_propose="est confirme",
            justification="Clarte.",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="faible",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="emission", horodatage=horodatage_utc(), acteur="agent")],
        )
        p_struct = Proposition(
            proposition_id="prop_struct",
            doc_id=doc_id,
            version_base=1,
            texte_propose="Fusionner les deux paragraphes",
            detail_structurel=DetailStructurel(
                operation="fusion",
                segments_cibles=[seg1["segment_id"], seg2["segment_id"]],
                apercu_structure="Paragraphe unique d'introduction",
            ),
            justification="Ameliorer la fluidite.",
            categorie="structure",
            gravite="information",
            portee="structurelle",
            niveau_confiance="faible",
            agent_emetteur="structurer",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="emission", horodatage=horodatage_utc(), acteur="agent")],
        )
        for p in (p1, p2, p3, p_struct):
            self._ajouter_proposition(p)
        self.depot.groupes_conflit[doc_id] = detecter_groupes_conflit([p1, p2, p3, p_struct])

        simu_ref = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["prop_1"], "simulation": True},
            headers=self.entetes,
        )
        self.assertEqual(simu_ref.status_code, 200)
        self.assertFalse(simu_ref.json()["applicable"])
        self.assertIn("NON_ACCEPTEE", simu_ref.json()["rapport"][0]["codes_refus"])

        app_ref = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["prop_1"], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(app_ref.status_code, 409)
        self.assertEqual(app_ref.json()["erreur"]["code"], "APPLICATION_REFUSEE")

        r_acc = self.client.post(
            "/v1/propositions/prop_1/decision",
            json={"decision": "accepter"},
            headers=self.entetes,
        )
        self.assertEqual(r_acc.status_code, 200)
        self.assertEqual(r_acc.json()["etat"], "acceptee")
        self.assertEqual(self.depot.propositions["prop_2"].etat, "en_attente")

        r_rem = self.client.post(
            "/v1/propositions/prop_1/decision",
            json={"decision": "remettre_en_attente"},
            headers=self.entetes,
        )
        self.assertEqual(r_rem.status_code, 200)
        self.assertEqual(r_rem.json()["etat"], "en_attente")

        self.client.post("/v1/propositions/prop_1/decision", json={"decision": "accepter"}, headers=self.entetes)
        self.client.post("/v1/propositions/prop_3/decision", json={"decision": "accepter"}, headers=self.entetes)
        self.client.post("/v1/propositions/prop_struct/decision", json={"decision": "accepter"}, headers=self.entetes)

        app_struct = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["prop_struct"], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(app_struct.status_code, 409)
        self.assertIn("PORTEE_NON_APPLICABLE", app_struct.json()["erreur"]["details"][0]["codes_refus"])

        app_ok = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["prop_1"], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(app_ok.status_code, 200)
        self.assertEqual(app_ok.json()["nouvelle_version"], 2)
        self.assertEqual(self.depot.propositions["prop_1"].etat, "appliquee")
        self.assertEqual(self.depot.propositions["prop_2"].etat, "obsolete")
        self.assertEqual(self.depot.propositions["prop_3"].etat, "acceptee")
        self.assertEqual(self.depot.propositions["prop_3"].version_base, 2)

        v1 = self.client.get(f"/v1/documents/{doc_id}/versions/1").json()
        v2 = self.client.get(f"/v1/documents/{doc_id}/versions/2").json()
        self.assertIn("100 euros", v1["contenu"])
        self.assertIn("120 euros", v2["contenu"])

        obs = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["prop_3"], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(obs.status_code, 409)
        self.assertEqual(obs.json()["erreur"]["code"], "VERSION_OBSOLETE")

        p_ref = Proposition(
            proposition_id="prop_ref",
            doc_id=doc_id,
            version_base=2,
            segment_id=seg2["segment_id"],
            extrait_original="calendrier",
            position_extrait=PositionExtrait(debut=3, fin=13),
            texte_propose="planning",
            justification="Test",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="faible",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[],
        )
        self._ajouter_proposition(p_ref)
        self.client.post("/v1/propositions/prop_ref/decision", json={"decision": "refuser"}, headers=self.entetes)
        r_inv = self.client.post(
            "/v1/propositions/prop_ref/decision",
            json={"decision": "remettre_en_attente"},
            headers=self.entetes,
        )
        self.assertEqual(r_inv.status_code, 409)
        self.assertEqual(r_inv.json()["erreur"]["code"], "ETAT_INVALIDE")

        toutes = self.client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
        self.assertEqual(len(toutes), 5)


if __name__ == "__main__":
    unittest.main()

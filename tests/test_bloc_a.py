"""Tests deterministes du Bloc A : configuration, journalisation et securite DEC-116."""

from pathlib import Path
import tempfile
import unittest
from fastapi.testclient import TestClient

from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale, NOM_ENTETE_JETON
from docagent.noyau.configuration import charger_configuration
from docagent.noyau.erreurs import ErreurConfiguration
from docagent.noyau.journalisation import masquer_secrets

DOSSIER_CONFIG = Path(__file__).resolve().parent.parent / "config"


class TestBlocA(unittest.TestCase):
    """Verifie le socle, la configuration YAML et le middleware DEC-116."""

    def setUp(self) -> None:
        """Prepare une application de test sur 127.0.0.1."""
        self.config = charger_configuration(DOSSIER_CONFIG)
        self.ctx = ContexteSecuriteLocale(
            hote="127.0.0.1",
            port=8000,
            origine_client="http://127.0.0.1:8000",
        )
        self.app = creer_application(self.config, contexte_securite=self.ctx)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8000")

    def test_chargement_configuration_valide(self) -> None:
        """Les trois fichiers YAML valides se chargent correctement."""
        self.assertEqual(self.config.regles.langue, "fr")
        self.assertIn("heuristique", self.config.modeles.ordre_repli)
        self.assertGreater(self.config.pipeline.taille_max_fichier_octets, 0)

    def test_rejet_configuration_invalide(self) -> None:
        """Une configuration manquante ou invalide echoue explicitement."""
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ErreurConfiguration):
                charger_configuration(Path(tmp))

    def test_ecoute_hors_127_interdite(self) -> None:
        """DEC-116 interdit toute ecoute hors 127.0.0.1."""
        with self.assertRaises(ValueError):
            ContexteSecuriteLocale(hote="0.0.0.0", port=8000)

    def test_sante_ok_et_entete_nosniff(self) -> None:
        """GET /v1/sante repond 200 sans secret et avec X-Content-Type-Options."""
        rep = self.client.get("/v1/sante")
        self.assertEqual(rep.status_code, 200)
        corps = rep.json()
        self.assertEqual(corps["statut"], "ok")
        self.assertIn("heuristique", corps["modes_disponibles"])
        self.assertEqual(rep.headers.get("x-content-type-options"), "nosniff")
        self.assertNotIn(self.ctx.jeton_session, rep.text)

    def test_rejet_host_invalide(self) -> None:
        """Un en-tete Host inattendu (DNS rebinding) est rejete en 403 ACCES_REFUSE."""
        rep = self.client.get("/v1/sante", headers={"Host": "evil.example:8000"})
        self.assertEqual(rep.status_code, 403)
        self.assertEqual(rep.json()["erreur"]["code"], "ACCES_REFUSE")

    def test_rejet_origin_invalide(self) -> None:
        """Une origine tierce est rejetee en 403 ACCES_REFUSE."""
        rep = self.client.get("/v1/sante", headers={"Origin": "https://site-tiers.example"})
        self.assertEqual(rep.status_code, 403)
        self.assertEqual(rep.json()["erreur"]["code"], "ACCES_REFUSE")

    def test_cors_limite_origine_exacte(self) -> None:
        """CORS autorise uniquement l'origine exacte du client, jamais '*'."""
        rep = self.client.options(
            "/v1/sante",
            headers={"Origin": "http://127.0.0.1:8000"},
        )
        self.assertEqual(rep.status_code, 204)
        self.assertEqual(
            rep.headers.get("access-control-allow-origin"),
            "http://127.0.0.1:8000",
        )

    def test_rejet_jeton_absent_ou_errone_sur_requete_modifiante(self) -> None:
        """Toute requete POST sans jeton valide est rejetee en 403 ACCES_REFUSE."""
        rep_sans = self.client.post("/v1/sante")
        self.assertEqual(rep_sans.status_code, 403)
        self.assertEqual(rep_sans.json()["erreur"]["code"], "ACCES_REFUSE")

        rep_faux = self.client.post(
            "/v1/sante",
            headers={NOM_ENTETE_JETON: "faux-jeton"},
        )
        self.assertEqual(rep_faux.status_code, 403)
        self.assertEqual(rep_faux.json()["erreur"]["code"], "ACCES_REFUSE")

    def test_rejet_jeton_dans_url(self) -> None:
        """DEC-116 : le jeton ne doit jamais etre transmis dans une URL."""
        rep = self.client.get(f"/v1/sante?token={self.ctx.jeton_session}")
        self.assertEqual(rep.status_code, 403)
        self.assertEqual(rep.json()["erreur"]["code"], "ACCES_REFUSE")

    def test_masquage_secrets_inv14(self) -> None:
        """INV-14 : les secrets generes a l'execution sont masques."""
        fausse_cle = "sk-" + "A1b2C3d4E5f6"
        texte = f"cle={fausse_cle} session={self.ctx.jeton_session}"
        filtre = masquer_secrets(texte, [self.ctx.jeton_session])
        self.assertNotIn(fausse_cle, filtre)
        self.assertNotIn(self.ctx.jeton_session, filtre)
        self.assertIn("[secret masque]", filtre)


if __name__ == "__main__":
    unittest.main()

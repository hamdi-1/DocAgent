"""Tests deterministes du Lot C : ingestion/offsets, heuristiques/maths, conflits/versions, securite et UI."""

import math
from pathlib import Path
import re
import unittest

from fastapi.testclient import TestClient

from docagent.agents.heuristiques import (
    executer_agent_coherence,
    executer_agent_editeur,
    extraire_montants_segment,
    normaliser_valeur_numerique,
)
from docagent.api.application import creer_application
from docagent.api.securite import ContexteSecuriteLocale, NOM_ENTETE_JETON
from docagent.ingestion.lecteur import ingerer_document, normaliser_avec_correspondance
from docagent.metriques.similarite import (
    calculer_distance_levenshtein,
    calculer_ratio_edition,
    calculer_similarite_cosinus,
    calculer_similarite_edition,
    calculer_similarite_jaccard,
)
from docagent.noyau.configuration import charger_configuration
from docagent.noyau.erreurs import ErreurDocAgent
from docagent.noyau.schemas import (
    DetailStructurel,
    EntreeHistorique,
    PositionExtrait,
    Proposition,
    horodatage_utc,
)
from docagent.propositions.service import detecter_groupes_conflit
from docagent.recherche.bm25 import IndexBM25
from docagent.segmentation.segmenteur import segmenter_version
from docagent.stockage.memoire import DepotMemoire

DOSSIER_CONFIG = Path(__file__).resolve().parent.parent / "config"


class TestLotC(unittest.TestCase):
    """Couvre C1, C2, C3, C4 et C5."""

    def setUp(self) -> None:
        """Initialise l'application de test sur 127.0.0.1."""
        self.config = charger_configuration(DOSSIER_CONFIG)
        self.depot = DepotMemoire()
        self.ctx = ContexteSecuriteLocale(hote="127.0.0.1", port=8000)
        self.app = creer_application(self.config, self.depot, self.ctx)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8000")
        self.entetes = {NOM_ENTETE_JETON: self.ctx.jeton_session}

    # --- C1 : Ingestion, BOM UTF-8, CRLF, titres Markdown et offsets Unicode ---

    def test_c1_bom_utf8_et_titres_suivis_immediatement_de_texte(self) -> None:
        """Gere le BOM UTF-8 sans faux drapeau et les titres Markdown sans ligne vide."""
        # BOM seul -> document vide rejete en 422
        with self.assertRaises(ErreurDocAgent) as ctx_vide:
            ingerer_document("bom_vide.md", b"\xef\xbb\xbf   \r\n", self.config)
        self.assertEqual(ctx_vide.exception.statut_http, 422)

        # BOM + titre suivi immediatement de texte + sous-titre immediat + bloc de code
        contenu_md = (
            "\ufeff# Titre Principal ##\r\n"
            "Premier paragraphe juste sous le titre.\r\n"
            "## Sous-section A\r\n"
            "Texte de la sous-section A.\r\n"
            "```python\r\n"
            "# Ceci est un commentaire Python, pas un titre Markdown\r\n"
            "x = 1\r\n"
            "```\r\n"
        ).encode("utf-8")

        doc, ver, texte_src = ingerer_document("guide.md", contenu_md, self.config)
        self.assertEqual(doc.titre, "Titre Principal")
        self.assertNotIn("caracteres_zero_largeur_detectes", doc.avertissements)
        self.assertEqual([n.titre for n in ver.hierarchie], ["Titre Principal", "Sous-section A"])

        segments, corrs = segmenter_version(doc.doc_id, 1, texte_src, self.config)
        self.assertEqual(len(segments), 3)
        self.assertEqual(segments[0].chemin_section, ["Titre Principal"])
        self.assertEqual(segments[0].texte, "Premier paragraphe juste sous le titre.")
        self.assertEqual(segments[1].chemin_section, ["Titre Principal", "Sous-section A"])
        self.assertEqual(segments[1].texte, "Texte de la sous-section A.")
        self.assertIn("# Ceci est un commentaire Python", segments[2].texte)
        self.assertIn("\r\n", ver.contenu or "")
        self.assertIn(segments[0].segment_id, corrs)

    def test_c1_crlf_caracteres_combines_et_tracabilite_application(self) -> None:
        """Preserve les fins de ligne CRLF et resout exactement les offsets avec accents combines."""
        texte_crlf_nfd = (
            "# Re\u0301sume\u0301\r\n"
            "La re\u0301union d'e\u0301te\u0301 pre\u0301voit\r\n"
            "au jour d'aujourd'hui un bilan.\r\n\r\n"
            "Second bloc intact.\r\n"
        )
        rep = self.client.post(
            "/v1/documents",
            files={"fichier": ("crlf_nfd.md", texte_crlf_nfd.encode("utf-8"), "text/markdown")},
            headers=self.entetes,
        )
        self.assertEqual(rep.status_code, 201)
        doc_id = rep.json()["doc_id"]
        self.assertEqual(rep.json()["titre"], "Résumé")

        ana = self.client.post(
            f"/v1/documents/{doc_id}/analyses",
            json={"version": 1},
            headers=self.entetes,
        ).json()
        self.assertEqual(ana["etat"], "terminee")

        props = self.client.get(f"/v1/documents/{doc_id}/propositions").json()["elements"]
        prop_style = next(p for p in props if p["categorie"] == "style")
        self.client.post(
            f"/v1/propositions/{prop_style['proposition_id']}/decision",
            json={"decision": "accepter"},
            headers=self.entetes,
        )
        r_app = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={
                "version_attendue": 1,
                "propositions": [prop_style["proposition_id"]],
                "simulation": False,
            },
            headers=self.entetes,
        )
        self.assertEqual(r_app.status_code, 200)
        v2_contenu: str = self.client.get(f"/v1/documents/{doc_id}/versions/2").json()["contenu"]
        self.assertIn("aujourd'hui un bilan.\r\n\r\nSecond bloc intact.\r\n", v2_contenu)
        self.assertNotIn("au jour d'aujourd'hui", v2_contenu)

        # Verification du refus CORRESPONDANCE_INCERTAINE si coupe au milieu d'un cluster combine
        texte_double_diac = "Mot e\u0301\u0331 fin."
        norm, corr, _ = normaliser_avec_correspondance(texte_double_diac)
        self.assertEqual(norm, "Mot \u00e9\u0331 fin.")
        self.assertEqual(len(corr), len(norm) + 1)

    # --- C2 : Heuristiques (montants, repetitions) et fonctions mathematiques ---

    def test_c2_montants_symbole_euro_formats_milliers_et_multiples_valeurs(self) -> None:
        """Detecte € en fin de phrase, formats de milliers, sans devise, et 3+ montants."""
        self.assertEqual(normaliser_valeur_numerique("1 250,50"), 1250.5)
        self.assertEqual(normaliser_valeur_numerique("1\u00a0200\u202f000"), 1200000.0)
        self.assertEqual(normaliser_valeur_numerique("1.200,00"), 1200.0)
        self.assertEqual(normaliser_valeur_numerique("1.500"), 1500.0)
        self.assertEqual(normaliser_valeur_numerique("1,5", "k€"), 1500.0)

        # Cas 1 : memes montants ecrits sous des formats differents -> aucune fausse alerte
        segs_egaux, _ = segmenter_version(
            "d_egal",
            1,
            "Le budget est de 1 200 €.\n\nRappel : 1200,00 euros soit 1.200 EUR.",
            self.config,
        )
        self.assertEqual(len(extraire_montants_segment(segs_egaux[0])), 1)
        idx_egal = IndexBM25(segs_egaux)
        props_eg, csts_eg = executer_agent_coherence("d_egal", 1, segs_egaux, idx_egal, self.config)
        self.assertEqual(props_eg, [])
        self.assertEqual(csts_eg, [])

        # Cas 2 : trois montants [1 000 €, 1 500 €, 1 000 €] avec segment long (> 220 car.)
        remplissage = "Contexte administratif detaille pour depasser cent quatre-vingts caracteres. " * 3
        texte_trois = (
            "Introduction : le budget initial s'eleve a 1 000 €.\n\n"
            f"{remplissage}Or une ligne mentionne un montant de 1 500 € dans ce tableau.\n\n"
            "Conclusion : l'enveloppe retenue demeure fixee a 1 000 €."
        )
        segs_trois, _ = segmenter_version("d_trois", 1, texte_trois, self.config)
        idx_trois = IndexBM25(segs_trois)
        props_tr, csts_tr = executer_agent_coherence("d_trois", 1, segs_trois, idx_trois, self.config)
        self.assertEqual(len(csts_tr), 1)
        self.assertEqual(len(props_tr), 1)
        self.assertEqual(props_tr[0].extrait_original, "1 500 €")
        self.assertEqual(props_tr[0].texte_propose, "1 000 €")
        # La preuve centree contient effectivement "1 500 €" malgre le long prefixe
        self.assertTrue(any("1 500 €" in pr.extrait for pr in props_tr[0].preuves))

        # Cas 3 : montants sans symbole monetaire en contexte budgetaire explicite
        segs_sans_dev, _ = segmenter_version(
            "d_sans",
            1,
            "Le budget initial est de 2 500 pour l'equipe.\n\nLe cout final atteint 3 200 sur l'exercice.",
            self.config,
        )
        props_sd, csts_sd = executer_agent_coherence(
            "d_sans", 1, segs_sans_dev, IndexBM25(segs_sans_dev), self.config
        )
        self.assertEqual(len(csts_sd), 1)
        self.assertEqual(len(props_sd), 1)
        self.assertEqual(props_sd[0].extrait_original, "3 200")
        self.assertEqual(props_sd[0].texte_propose, "2 500")

    def test_c2_repetitions_legitimes_vs_suspectes_et_fonctions_mathematiques(self) -> None:
        """Ignore 'nous nous' / 'vous vous' / 'faire faire' mais detecte 'le le' / 'tres tres'."""
        texte_mixte = (
            "Nous nous engageons a faire faire un audit si vous vous inscrivez, en en parlant.\n\n"
            "Mais le le rapport est tres tres confus en en France."
        )
        segs, _ = segmenter_version("d_rep", 1, texte_mixte, self.config)
        props = executer_agent_editeur("d_rep", 1, segs, self.config)
        extraits = {p.extrait_original for p in props}
        self.assertEqual(extraits, {"le le", "tres tres", "en en"})

        # Proprietes mathematiques de distance et de similarite (INV-18)
        self.assertEqual(calculer_distance_levenshtein("", ""), 0)
        self.assertEqual(calculer_distance_levenshtein("chat", "chat"), 0)
        self.assertEqual(
            calculer_distance_levenshtein("chien", "niche"),
            calculer_distance_levenshtein("niche", "chien"),
        )
        d_ab = calculer_distance_levenshtein("abc", "axc")
        d_bc = calculer_distance_levenshtein("axc", "axy")
        d_ac = calculer_distance_levenshtein("abc", "axy")
        self.assertLessEqual(d_ac, d_ab + d_bc)

        self.assertEqual(calculer_ratio_edition("", ""), 0.0)
        self.assertEqual(calculer_similarite_edition("", ""), 1.0)
        self.assertAlmostEqual(calculer_similarite_cosinus([1.0, 0.0], [1.0, 0.0]), 1.0)
        self.assertAlmostEqual(calculer_similarite_cosinus([1.0, 0.0], [-1.0, 0.0]), -1.0)
        self.assertEqual(calculer_similarite_jaccard("chat noir", "noir chien"), 1.0 / 3.0)
        self.assertEqual(calculer_similarite_jaccard("", ""), 1.0)

        for vec_a, vec_b in (
            ([], []),
            ([1.0], [1.0, 2.0]),
            ([0.0, 0.0], [1.0, 0.0]),
            ([1e-15, 0.0], [1.0, 0.0]),
            ([math.nan, 1.0], [1.0, 1.0]),
            ([math.inf, 1.0], [1.0, 1.0]),
        ):
            with self.assertRaises(ValueError):
                calculer_similarite_cosinus(vec_a, vec_b)

    # --- C3 : Conflits transitifs, plages non applicables et reevaluation DEC-118 ---

    def test_c3_transitivite_conflits_plages_non_applicables_et_reevaluation(self) -> None:
        """Verifie la transitivite, la non-reservation de plage et la reevaluation cibler."""
        rep = self.client.post(
            "/v1/documents",
            files={
                "fichier": (
                    "conflits.md",
                    b"# Section\n\nAlpha beta gamma delta epsilon.\n\nSecond paragraphe independant.\n",
                    "text/markdown",
                )
            },
            headers=self.entetes,
        )
        doc_id = rep.json()["doc_id"]
        segs = self.client.get(f"/v1/documents/{doc_id}/versions/1/segments").json()["elements"]
        seg1_id = segs[0]["segment_id"]
        seg2_id = segs[1]["segment_id"]

        # 1. Transitivite : p1 [0,10] chevauche p2 [6,16], p2 chevauche p3 [11,22], p1 ne chevauche pas p3
        p1 = Proposition(
            proposition_id="p_tr_1",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg1_id,
            extrait_original="Alpha beta",
            position_extrait=PositionExtrait(debut=0, fin=10),
            texte_propose="ALPHA BETA",
            justification="Test 1",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="moyenne",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="init", horodatage=horodatage_utc(), acteur="agent")],
        )
        p2 = Proposition(
            proposition_id="p_tr_2",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg1_id,
            extrait_original="beta gamma",
            position_extrait=PositionExtrait(debut=6, fin=16),
            texte_propose="BETA GAMMA",
            justification="Test 2",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="moyenne",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="acceptee",
            historique=[EntreeHistorique(etat="acceptee", motif="init", horodatage=horodatage_utc(), acteur="utilisateur")],
        )
        p3 = Proposition(
            proposition_id="p_tr_3",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg1_id,
            extrait_original="gamma delta",
            position_extrait=PositionExtrait(debut=11, fin=22),
            texte_propose="GAMMA DELTA",
            justification="Test 3",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="moyenne",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="init", horodatage=horodatage_utc(), acteur="agent")],
        )
        p_indep = Proposition(
            proposition_id="p_indep_seg2",
            doc_id=doc_id,
            version_base=1,
            segment_id=seg2_id,
            extrait_original="independant",
            position_extrait=PositionExtrait(debut=18, fin=29),
            texte_propose="autonome",
            justification="Test independant",
            categorie="style",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="moyenne",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="acceptee",
            historique=[EntreeHistorique(etat="acceptee", motif="init", horodatage=horodatage_utc(), acteur="utilisateur")],
        )
        p_struct_pont = Proposition(
            proposition_id="p_struct_pont",
            doc_id=doc_id,
            version_base=1,
            texte_propose="Fusionner les deux paragraphes",
            detail_structurel=DetailStructurel(
                operation="fusion",
                segments_cibles=[seg1_id, seg2_id],
                apercu_structure="Paragraphe fusionne",
            ),
            justification="Pont structurel",
            categorie="structure",
            gravite="information",
            portee="structurelle",
            niveau_confiance="faible",
            agent_emetteur="structurer",
            mode_traitement="heuristique",
            etat="en_attente",
            historique=[EntreeHistorique(etat="en_attente", motif="init", horodatage=horodatage_utc(), acteur="agent")],
        )

        groupes_txt = detecter_groupes_conflit([p1, p2, p3])
        self.assertEqual(len(groupes_txt), 1)
        self.assertEqual(groupes_txt[0].propositions, ["p_tr_1", "p_tr_2", "p_tr_3"])

        for p in (p1, p2, p3, p_indep, p_struct_pont):
            self.depot.propositions[p.proposition_id] = p
            self.depot.propositions_par_doc[doc_id].append(p.proposition_id)
        self.depot.groupes_conflit[doc_id] = detecter_groupes_conflit(
            [p1, p2, p3, p_indep, p_struct_pont]
        )

        # 2. p1 (en_attente -> NON_ACCEPTEE) ne doit PAS reserver de plage contre p2 (acceptee) !
        simu_mixte = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["p_tr_1", "p_tr_2"], "simulation": True},
            headers=self.entetes,
        ).json()
        self.assertFalse(simu_mixte["applicable"])
        rap_par_id = {r["proposition_id"]: r for r in simu_mixte["rapport"]}
        self.assertEqual(rap_par_id["p_tr_1"]["codes_refus"], ["NON_ACCEPTEE"])
        self.assertTrue(rap_par_id["p_tr_2"]["applicable"])
        self.assertEqual(rap_par_id["p_tr_2"]["codes_refus"], [])

        # 3. Application de p2 sur seg1 : p_indep_seg2 sur seg2 DOIT rester acceptee et passer a v2 !
        app_p2 = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ["p_tr_2"], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(app_p2.status_code, 200)
        self.assertEqual(self.depot.propositions["p_tr_2"].etat, "appliquee")
        self.assertEqual(self.depot.propositions["p_tr_1"].etat, "obsolete")
        self.assertEqual(self.depot.propositions["p_tr_3"].etat, "obsolete")
        self.assertEqual(self.depot.propositions["p_struct_pont"].etat, "obsolete")
        # La proposition sans rapport sur seg2 n'est PAS rendue obsolete !
        self.assertEqual(self.depot.propositions["p_indep_seg2"].etat, "acceptee")
        self.assertEqual(self.depot.propositions["p_indep_seg2"].version_base, 2)

        # 4. Modification structurelle (scission par double saut de ligne) -> v3 structurelle
        p_scission = Proposition(
            proposition_id="p_scission_txt",
            doc_id=doc_id,
            version_base=2,
            segment_id=seg1_id,
            extrait_original="BETA GAMMA",
            position_extrait=PositionExtrait(debut=6, fin=16),
            texte_propose="BETA\n\nGAMMA",
            justification="Scission en deux paragraphes",
            categorie="redaction",
            gravite="mineure",
            portee="textuelle",
            niveau_confiance="moyenne",
            agent_emetteur="editeur",
            mode_traitement="heuristique",
            etat="acceptee",
            historique=[],
        )
        self.depot.propositions["p_scission_txt"] = p_scission
        self.depot.propositions_par_doc[doc_id].append("p_scission_txt")

        app_scission = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 2, "propositions": ["p_scission_txt"], "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(app_scission.status_code, 200)
        v3 = self.client.get(f"/v1/documents/{doc_id}/versions/3").json()
        self.assertTrue(v3["est_structurelle"])
        self.assertEqual(self.depot.propositions["p_indep_seg2"].etat, "obsolete")
        self.assertEqual(
            self.depot.propositions["p_indep_seg2"].historique[-1].motif,
            "restructuration",
        )

    # --- C4 : Securite (jeton non ASCII, localhost vs 127.0.0.1, CSP et en-tetes) ---

    def test_c4_jeton_non_ascii_coherence_localhost_et_entetes_csp(self) -> None:
        """Un jeton non ASCII renvoie 403 (jamais 500), localhost est refuse et la CSP est valide."""
        # Jeton non ASCII transmis en octets bruts dans l'en-tete HTTP -> 403 ACCES_REFUSE (pas 500)
        for mauvais_jeton in (b"", b"faux", b"jeton-\xe9-\xfc", "jeton-€".encode("utf-8"), b"x" * 600):
            rep = self.client.post(
                "/v1/documents/doc_x/analyses",
                json={"version": 1},
                headers={NOM_ENTETE_JETON: mauvais_jeton},
            )
            self.assertEqual(rep.status_code, 403)
            self.assertEqual(rep.json()["erreur"]["code"], "ACCES_REFUSE")

        # Coherence stricte 127.0.0.1 : Host localhost et Origin localhost rejetes en 403
        rep_host_loc = self.client.get("/v1/sante", headers={"Host": "localhost:8000"})
        self.assertEqual(rep_host_loc.status_code, 403)
        rep_orig_loc = self.client.get(
            "/v1/sante", headers={"Origin": "http://localhost:8000"}
        )
        self.assertEqual(rep_orig_loc.status_code, 403)
        rep_referer_tiers = self.client.post(
            "/v1/documents/doc_x/analyses",
            json={"version": 1},
            headers={**self.entetes, "Referer": "https://attaquant.example/page"},
        )
        self.assertEqual(rep_referer_tiers.status_code, 403)

        with self.assertRaises(ValueError):
            ContexteSecuriteLocale(
                hote="127.0.0.1", port=8000, origine_client="http://localhost:8000"
            )

        # Verification des en-tetes de securite et du nonce CSP sur GET /
        rep_ui = self.client.get("/")
        self.assertEqual(rep_ui.status_code, 200)
        self.assertEqual(rep_ui.headers.get("x-frame-options"), "DENY")
        self.assertEqual(rep_ui.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(rep_ui.headers.get("referrer-policy"), "no-referrer")
        self.assertEqual(rep_ui.headers.get("cache-control"), "no-store")
        csp = rep_ui.headers.get("content-security-policy", "")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        m_nonce = re.search(r"script-src 'nonce-([^']+)'", csp)
        self.assertIsNotNone(m_nonce)
        assert m_nonce is not None
        nonce = m_nonce.group(1)
        self.assertIn(f"script-src 'nonce-{nonce}' 'self'", csp)
        self.assertIn(f"style-src 'nonce-{nonce}' 'self'", csp)
        self.assertIn(f'<script nonce="{nonce}">', rep_ui.text)
        if "<style" in rep_ui.text:
            self.assertIn(f'<style nonce="{nonce}">', rep_ui.text)
        else:
            self.assertIn('rel="stylesheet"', rep_ui.text)

        # Cache-Control: no-store egalement present sur les reponses API JSON
        rep_sante = self.client.get("/v1/sante")
        self.assertEqual(rep_sante.headers.get("cache-control"), "no-store")
        self.assertEqual(rep_sante.headers.get("x-frame-options"), "DENY")

    # --- C5 : Pagination > 50 propositions et application groupee mixte ---

    def test_c5_plus_de_50_propositions_filtres_et_lot_mixte(self) -> None:
        """Verifie la navigation > 50 propositions, les filtres et le diagnostic de lot mixte."""
        lignes = ["# Grand Document"] + [f"Paragraphe numero {i} stable." for i in range(65)]
        rep_imp = self.client.post(
            "/v1/documents",
            files={"fichier": ("grand_65.md", "\n\n".join(lignes).encode("utf-8"), "text/markdown")},
            headers=self.entetes,
        )
        self.assertEqual(rep_imp.status_code, 201)
        doc_id = rep_imp.json()["doc_id"]
        segs = self.client.get(
            f"/v1/documents/{doc_id}/versions/1/segments", params={"limite": 100}
        ).json()["elements"]
        self.assertEqual(len(segs), 65)

        # Creation de 60 propositions textuelles + 1 proposition structurelle
        for idx in range(60):
            seg = segs[idx]
            p = Proposition(
                proposition_id=f"p_60_{idx:02d}",
                doc_id=doc_id,
                version_base=1,
                segment_id=seg["segment_id"],
                extrait_original="stable",
                position_extrait=PositionExtrait(debut=len(seg["texte"]) - 7, fin=len(seg["texte"]) - 1),
                texte_propose="valide",
                justification="Amelioration lexicale.",
                categorie="style",
                gravite="mineure",
                portee="textuelle",
                niveau_confiance="moyenne",
                agent_emetteur="editeur" if idx % 2 == 0 else "coherence",
                mode_traitement="heuristique",
                etat="acceptee" if idx in (0, 55) else "en_attente",
                historique=[],
            )
            self.depot.propositions[p.proposition_id] = p
            self.depot.propositions_par_doc[doc_id].append(p.proposition_id)

        p_struct_acc = Proposition(
            proposition_id="p_struct_61",
            doc_id=doc_id,
            version_base=1,
            texte_propose="Reorganiser la fin du document",
            detail_structurel=DetailStructurel(
                operation="ajout_section",
                segments_cibles=[segs[60]["segment_id"]],
                apercu_structure="## Annexe",
            ),
            justification="Structure consultative.",
            categorie="structure",
            gravite="information",
            portee="structurelle",
            niveau_confiance="faible",
            agent_emetteur="structurer",
            mode_traitement="heuristique",
            etat="acceptee",
            historique=[],
        )
        self.depot.propositions["p_struct_61"] = p_struct_acc
        self.depot.propositions_par_doc[doc_id].append("p_struct_61")

        # Navigation paginee sur les 61 propositions (50 + 11)
        p_page1 = self.client.get(
            f"/v1/documents/{doc_id}/propositions", params={"limite": 50}
        ).json()
        self.assertEqual(len(p_page1["elements"]), 50)
        self.assertIsNotNone(p_page1["suivant"])
        p_page2 = self.client.get(
            f"/v1/documents/{doc_id}/propositions",
            params={"limite": 50, "curseur": p_page1["suivant"]},
        ).json()
        self.assertEqual(len(p_page2["elements"]), 11)
        self.assertIsNone(p_page2["suivant"])

        # Filtre etat=acceptee retrouve les propositions des deux pages (idx 0, idx 55 et struct)
        p_acc = self.client.get(
            f"/v1/documents/{doc_id}/propositions", params={"etat": "acceptee", "limite": 50}
        ).json()["elements"]
        ids_acc = [p["proposition_id"] for p in p_acc]
        self.assertEqual(ids_acc, ["p_60_00", "p_60_55", "p_struct_61"])

        # Lot mixte : simulation diagnostique -> isole les applicables et signale PORTEE_NON_APPLICABLE
        diag = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ids_acc, "simulation": True},
            headers=self.entetes,
        ).json()
        self.assertFalse(diag["applicable"])
        ids_applicables = [r["proposition_id"] for r in diag["rapport"] if r["applicable"]]
        refus = {r["proposition_id"]: r["codes_refus"] for r in diag["rapport"] if not r["applicable"]}
        self.assertEqual(ids_applicables, ["p_60_00", "p_60_55"])
        self.assertEqual(refus, {"p_struct_61": ["PORTEE_NON_APPLICABLE"]})

        # Application du sous-ensemble applicable -> v2 creee proprement
        res_app = self.client.post(
            f"/v1/documents/{doc_id}/applications",
            json={"version_attendue": 1, "propositions": ids_applicables, "simulation": False},
            headers=self.entetes,
        )
        self.assertEqual(res_app.status_code, 200)
        self.assertEqual(res_app.json()["nouvelle_version"], 2)


if __name__ == "__main__":
    unittest.main()

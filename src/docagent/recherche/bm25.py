"""Index lexical BM25 en Python pur pour le francais (DEC-105, DEC-117)."""

from collections import Counter
import math
import re

from docagent.noyau.schemas import ElementRecherche, Segment

MOTIF_JETON: re.Pattern[str] = re.compile(r"[a-zA-Z0-9\u00c0-\u017f]+")


def tokeniser_francais(texte: str) -> list[str]:
    """Decoupe un texte francais en jetons normalises en minuscules."""
    return [m.group(0).lower() for m in MOTIF_JETON.finditer(texte)]


class IndexBM25:
    """Index Okapi BM25 en memoire pour une version d'un document."""

    def __init__(
        self,
        segments: list[Segment],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        """Construit l'index lexical a partir des segments d'une version."""
        self._segments: list[Segment] = list(segments)
        self._k1: float = k1
        self._b: float = b
        self._freq_docs: list[Counter[str]] = []
        self._longueurs: list[int] = []
        self._df: Counter[str] = Counter()

        for seg in self._segments:
            jetons = tokeniser_francais(seg.texte)
            compteur = Counter(jetons)
            self._freq_docs.append(compteur)
            self._longueurs.append(len(jetons))
            for terme in compteur:
                self._df[terme] += 1

        n = len(self._segments)
        self._longueur_moyenne: float = (
            sum(self._longueurs) / n if n > 0 else 0.0
        )

    def rechercher(self, requete: str, k: int) -> list[ElementRecherche]:
        """Classe les segments les plus pertinents (scores >= 0, ordre deterministe)."""
        jetons_req = tokeniser_francais(requete)
        n = len(self._segments)
        if not jetons_req or n == 0 or self._longueur_moyenne == 0.0:
            return []

        scores: list[tuple[float, Segment]] = []
        for idx, seg in enumerate(self._segments):
            tf_doc = self._freq_docs[idx]
            dl = self._longueurs[idx]
            score: float = 0.0
            for terme in jetons_req:
                tf = tf_doc.get(terme, 0)
                if tf == 0:
                    continue
                df = self._df.get(terme, 0)
                idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
                numerateur = tf * (self._k1 + 1.0)
                denominateur = tf + self._k1 * (
                    1.0 - self._b + self._b * (dl / self._longueur_moyenne)
                )
                score += idf * (numerateur / denominateur)
            if score > 0.0:
                scores.append((round(score, 6), seg))

        scores.sort(key=lambda paire: (-paire[0], paire[1].segment_id))
        resultats: list[ElementRecherche] = []
        for rang, (score_val, seg) in enumerate(scores[:k], start=1):
            resultats.append(
                ElementRecherche(
                    segment_id=seg.segment_id,
                    extrait=seg.texte[:240],
                    rang_dense=None,
                    rang_lexical=rang,
                    score_fusion=score_val,
                )
            )
        return resultats

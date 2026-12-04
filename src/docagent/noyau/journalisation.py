"""Journalisation sans secrets ni contenu documentaire inutile (INV-14)."""

import logging
import re

MOTIFS_SECRETS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._-]+"),
    re.compile(r"(?i)(token|jeton|api[_-]?key)\s*[=:]\s*[^\s,;]+"),
)


def masquer_secrets(texte: str, secrets_connus: list[str] | None = None) -> str:
    """Remplace les secrets connus et motifs de cles par un marqueur d'expurgation."""
    resultat: str = texte
    for secret in secrets_connus or []:
        if secret:
            resultat = resultat.replace(secret, "[secret masque]")
    for motif in MOTIFS_SECRETS:
        resultat = motif.sub("[secret masque]", resultat)
    return resultat


class FiltreSecrets(logging.Filter):
    """Filtre de journalisation expurgeant tout secret avant emission."""

    def __init__(self, secrets_connus: list[str] | None = None) -> None:
        """Initialise le filtre avec la liste optionnelle des secrets de session."""
        super().__init__()
        self._secrets_connus: list[str] = list(secrets_connus or [])

    def ajouter_secret(self, secret: str) -> None:
        """Ajoute un secret a masquer dynamiquement (ex. jeton de session)."""
        if secret and secret not in self._secrets_connus:
            self._secrets_connus.append(secret)

    def filter(self, record: logging.LogRecord) -> bool:
        """Expurge le message formate avant son ecriture."""
        message: str = record.getMessage()
        record.msg = masquer_secrets(message, self._secrets_connus)
        record.args = ()
        return True


def creer_journal(
    nom: str,
    secrets_connus: list[str] | None = None,
) -> tuple[logging.Logger, FiltreSecrets]:
    """Construit un logger configure avec le filtre anti-fuite de secrets."""
    journal: logging.Logger = logging.getLogger(nom)
    journal.setLevel(logging.INFO)
    filtre: FiltreSecrets = FiltreSecrets(secrets_connus)
    journal.filters.clear()
    journal.addFilter(filtre)
    return journal, filtre

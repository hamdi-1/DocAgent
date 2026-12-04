"""Point d'entree ASGI pour les deploiements serverless (ex. Vercel)."""

from docagent.serveur import construire_application_serveur

app, _hote, _port = construire_application_serveur()

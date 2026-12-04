# DocAgent

DocAgent est un assistant d'analyse et de révision documentaire multi-agents avec validation humaine. Il analyse des documents texte (`.txt` et `.md`), identifie des incohérences et des axes d'amélioration appuyés par des preuves extraites du texte, puis laisse l'utilisateur décider de chaque modification avant de créer une nouvelle version.

---

## 1. Présentation

### Objectif et problèmes résolus

La relecture de documents longs pour repérer des incohérences (dates, montants), des lourdeurs rédactionnelles ou des défauts de structure demande beaucoup de temps. À l'inverse, les outils d'édition entièrement automatiques modifient souvent le texte sans justification ni contrôle fiable.

DocAgent répond à ces difficultés en combinant analyse structurée, recherche lexicale, traçabilité des preuves et gestion de versions.

### Principe fondamental

> **Le système propose, l'utilisateur décide.**

Aucune modification n'est appliquée automatiquement au document : chaque proposition est d'abord soumise à l'état `en_attente`, peut être **acceptée**, **refusée** ou **remise en attente**, puis simulée (aperçu du *diff*) avant une application explicite qui crée une **nouvelle version** tout en conservant les versions précédentes intactes.

### Fonctionnalités principales (les cinq objectifs du challenge)

1. **Ingestion, segmentation et synthèse documentaire**
   - Importation de fichiers **TXT et Markdown** en UTF-8 (avec ou sans BOM, fins de ligne LF ou CRLF), avec contrôle de taille et normalisation Unicode (NFC) préservant les positions exactes dans le texte source.
   - Découpage structurel en segments (titres et paragraphes) dotés d'identifiants stables par version.
   - Génération d'une synthèse concise du document lorsque Gemini est configuré.

2. **Analyse multi-agents et propositions traçables**
   - Orchestration de quatre agents spécialisés : **Structurer** (pistes structurelles consultatives), **Éditeur** (répétitions, formulations lourdes, améliorations rédactionnelles), **Cohérence** (écarts de dates et de montants) et **Vérificateur** (contrôle strict de chaque proposition : extrait exact, citations vérifiées et détection de motifs suspects).
   - Déduplication des propositions lors d'analyses successives et regroupement automatique des propositions en conflit.

3. **Recherche lexicale BM25**
   - Construction d'un index lexical **BM25** par version analysée, permettant de rechercher rapidement des passages pertinents dans le document et d'alimenter le contexte transmis aux agents.

4. **Validation humaine, versionnage et export**
   - Revue interactive proposition par proposition (accepter, refuser, remettre en attente) avec consultation des preuves et de l'historique.
   - Simulation du *diff* avant application, application atomique créant une nouvelle version immuable, comparaison (*diff*) entre deux versions et export en Markdown (`.md`), texte brut (`.txt`) ou rapport structuré (`.json`).

5. **Sécurité, persistance et résilience**
   - Traitement du contenu documentaire comme donnée non fiable (jamais exécuté, affichage sécurisé sans `innerHTML`), en-têtes HTTP de sécurité (CSP à nonce, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`) et protection des requêtes d'écriture par jeton de session.
   - Persistance durable dans **SQLite** et bascule automatique en **mode heuristique** lorsque Gemini n'est pas configuré ou est indisponible.

### Architecture générale

- **Frontend** : application web React 19, TypeScript, Vite 8 et Tailwind CSS (`frontend/`).
- **Backend** : API REST Python avec FastAPI, Pydantic v2 et Uvicorn (`src/docagent/`).
- **Base de données** : SQLite (`data/docagent.sqlite3` par défaut) pour la persistance des documents, versions, analyses, propositions, décisions et sessions ; l'index BM25 est reconstruit au redémarrage.
- **Fournisseur IA (optionnel)** : API Google Gemini via le SDK officiel `google-genai`, avec validation stricte des citations locales et repli automatique vers les agents heuristiques déterministes.

---

## 2. Prérequis

| Outil | Version minimale / compatible | Rôle |
|---|---|---|
| **Python** | `>= 3.11` (testé avec **Python 3.14.10**) | Exécution du Backend FastAPI et des tests |
| **Node.js** | `>= 24` recommandé (testé avec **Node.js 26.13.0**, image Docker `node:24-alpine`) | Installation, lint et build du Frontend React/Vite |
| **npm** | Fourni avec Node.js (testé avec **npm 11.20.0**) | Gestion des paquets Frontend (`npm ci`, `npm run build`) |
| **Git** | Optionnel (uniquement pour cloner le dépôt) | Récupération du code source |
| **Docker** | Optionnel (uniquement pour l'exécution en conteneur) | Construction et lancement via le [Dockerfile](Dockerfile) |

**Environnement testé :** Windows (PowerShell), Python 3.14.10, Node.js 26.13.0 et npm 11.20.0. Les versions Python 3.11, 3.12 et 3.13 sont déclarées compatibles dans [pyproject.toml](pyproject.toml), mais n'ont pas fait l'objet d'une campagne de tests spécifique. Des commandes équivalentes pour Linux et macOS sont indiquées ci-dessous.

---

## 3. Installation depuis zéro

Exécutez les étapes suivantes dans l'ordre, depuis le répertoire où vous souhaitez installer le projet.

### Étape 1 — Cloner le dépôt

```powershell
git clone <URL_DU_DEPOT>
cd DocAgent-Public
```

*(Si vous disposez déjà d'une archive locale du projet, décompressez-la et placez-vous à la racine du dossier `DocAgent-Public`.)*

### Étape 2 — Créer et activer l'environnement virtuel Python

**Windows (PowerShell) :**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS :**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Étape 3 — Installer les dépendances Backend

Avec l'environnement virtuel activé, installez le paquet en mode éditable ainsi que les dépendances de test (`pytest`, `httpx`) :

```powershell
pip install -e ".[dev]"
```

*(Pour une installation sans les outils de test : `pip install -e .`.)*

### Étape 4 — Installer les dépendances Frontend

Depuis la racine du projet, installez exactement les versions verrouillées dans `frontend/package-lock.json` :

```powershell
cd frontend
npm ci
cd ..
```

---

## 4. Configuration

Le fichier [.env.example](.env.example) recense les variables d'environnement reconnues par le serveur :

| Variable | Valeur par défaut | Description |
|---|---|---|
| `DOCAGENT_PORT` | `8000` | Port d'écoute HTTP du Backend |
| `DOCAGENT_DB_PATH` | `data/docagent.sqlite3` | Chemin du fichier SQLite |
| `DOCAGENT_PUBLIC_MODE` | `false` | Mode local (`false`, écoute sur `127.0.0.1`) ou mode public (`true`) |
| `DOCAGENT_ORIGINE_CLIENT` | `http://127.0.0.1:8000` | Origine autorisée en mode local |
| `DOCAGENT_FRONTEND_DIR` | `frontend/dist` | Dossier contenant le build Frontend servi par le Backend |
| `GEMINI_API_KEY` | *(vide)* | Clé API Google Gemini (optionnelle) |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Nom du modèle Gemini utilisé lorsque `GEMINI_API_KEY` est définie |

> **Important :** le serveur ne charge pas automatiquement un fichier `.env`. Les variables d'environnement doivent être exportées dans le terminal avant de lancer le Backend.

### Obtenir une clé API Gemini (Google AI Studio)

1. Rendez-vous sur <https://aistudio.google.com/> et connectez-vous avec un compte Google.
2. Ouvrez la section **Get API key** (ou **API keys**).
3. Créez une nouvelle clé API et copiez-la dans un emplacement sécurisé.

### Configurer `GEMINI_API_KEY` dans le terminal

**Windows (PowerShell) :**

```powershell
$env:GEMINI_API_KEY = "votre_cle_api_gemini"
$env:GEMINI_MODEL = "gemini-3.8-flash"
```

**Linux / macOS :**

```bash
export GEMINI_API_KEY="votre_cle_api_gemini"
export GEMINI_MODEL="gemini-3.8-flash"
```

### Bonnes pratiques de sécurité

- **Ne jamais inscrire `GEMINI_API_KEY` directement dans le code source**, ni dans un fichier suivi par Git.
- **Ne jamais publier votre clé** dans un dépôt public, un journal ou une capture d'écran. Le fichier [.gitignore](.gitignore) exclut déjà `.env` et `.env.*` (à l'exception de [.env.example](.env.example)).

### Fonctionnement en mode heuristique (sans Gemini ou en cas d'indisponibilité)

DocAgent fonctionne intégralement **sans clé Gemini** :

- Si `GEMINI_API_KEY` n'est pas définie, le serveur démarre automatiquement en **mode heuristique**.
- Si `GEMINI_API_KEY` est définie mais que l'API Gemini devient indisponible (erreur réseau, erreur `503`, quota dépassé `429`, délai dépassé ou sortie invalide), chaque agent bascule automatiquement sur son implémentation heuristique déterministe (Structurer, Éditeur, Cohérence, Vérificateur).
- En mode heuristique, toutes les fonctions de base restent opérationnelles (import, segmentation, recherche BM25, détection d'incohérences de dates/montants, répétitions, propositions structurelles consultatives, validation humaine, diff, versionnage et export). Seule la génération avancée par LLM (dont la synthèse Gemini) est désactivée.

### Intégration externe Backend-to-Backend (API Key optionnelle)

Pour appeler les endpoints `/v1` depuis le backend d'une application web externe sans cookie de session navigateur ni jeton CSRF, vous pouvez définir la variable d'environnement optionnelle `DOCAGENT_API_KEY` :

- **Désactivée par défaut** : si `DOCAGENT_API_KEY` est absente ou vide, l'authentification par clé API est désactivée et le comportement existant (session + CSRF en mode public, jeton local en mode local) reste strictement inchangé.
- **Authentification** : lorsque `DOCAGENT_API_KEY` est configurée, le backend hôte transmet la clé dans l'en-tête HTTP `X-DocAgent-API-Key` sur les routes `/v1/*`. La clé est comparée en temps constant (`secrets.compare_digest`).
- **Sécurité et isolation** :
  - Ne jamais exposer `DOCAGENT_API_KEY` dans le frontend, le HTML, le JavaScript, les URL (paramètres de requête bloqués), les réponses API, les journaux ou le dépôt Git.
  - Les deux modes d'authentification restent isolés : les documents créés via `X-DocAgent-API-Key` appartiennent à un propriétaire dédié (`api_key`), distinct des sessions navigateur (`usr_*` ou `local`). Une clé invalide sur `/v1/*` est rejetée immédiatement en `401`.
  - L'authentification par session et CSRF continue de fonctionner normalement pour les utilisateurs de l'interface web.

**Exemple d'appel depuis un backend externe (Python / `httpx`) :**

```python
import os
import httpx

DOCAGENT_URL = os.environ["DOCAGENT_URL"]        # ex. https://docagent.example ou http://127.0.0.1:8000
DOCAGENT_API_KEY = os.environ["DOCAGENT_API_KEY"]

headers = {"X-DocAgent-API-Key": DOCAGENT_API_KEY}

with httpx.Client(base_url=DOCAGENT_URL, headers=headers, timeout=30.0) as client:
    # 1. Importer un document Markdown
    import_resp = client.post(
        "/v1/documents",
        files={"fichier": ("note.md", b"# Note\n\nContenu a relire.\n", "text/markdown")},
    )
    import_resp.raise_for_status()
    doc_id = import_resp.json()["doc_id"]

    # 2. Lancer l'analyse et lire les documents accessibles au backend
    analyse_resp = client.post(f"/v1/documents/{doc_id}/analyses", json={"version": 1})
    analyse_resp.raise_for_status()
    liste_resp = client.get("/v1/documents")
    liste_resp.raise_for_status()
```

---

## 5. Construction et lancement

### Mode normal (recommandé pour utiliser l'application)

#### 1. Construire le Frontend

Depuis la racine du projet :

```powershell
cd frontend
npm run build
cd ..
```

**Pourquoi cette étape est indispensable avant de lancer le Backend ?**  
En mode normal, le Backend FastAPI sert directement l'interface React compilée depuis `frontend/dist` sur la **même origine** que l'API (`http://127.0.0.1:8000`). Ce fonctionnement permet au serveur d'injecter dynamiquement le jeton de session (`JETON_SESSION`) et la politique CSP à nonce dans `index.html`. Si `frontend/dist` n'a pas été construit, le Backend bascule sur une page HTML minimale de secours et l'interface React complète n'est pas disponible.

#### 2. Lancer le Backend sur `127.0.0.1:8000`

Depuis la racine du projet, avec l'environnement virtuel `.venv` activé :

```powershell
python -m docagent.serveur
```

*(Sous Linux / macOS, si `python` n'est pas aliasé : `python3 -m docagent.serveur`.)*

#### 3. Ouvrir l'application

Accédez à l'interface dans votre navigateur à l'adresse :

<http://127.0.0.1:8000/>

Le serveur écoute exclusivement sur l'interface locale `127.0.0.1:8000` lorsque `DOCAGENT_PUBLIC_MODE=false` (valeur par défaut).

---

### Mode développement (avec rechargement à chaud du Frontend)

Si vous modifiez le code Frontend et souhaitez profiter du rechargement à chaud (*HMR*) de Vite, utilisez **deux terminaux** :

**Terminal 1 — Backend FastAPI (`127.0.0.1:8000`) :**

```powershell
.\.venv\Scripts\Activate.ps1
python -m docagent.serveur
```

**Terminal 2 — Serveur de développement Vite :**

```powershell
cd frontend
npm run dev
```

Vite démarre sur `127.0.0.1` (par défaut `http://127.0.0.1:5173/`) et redirige automatiquement les requêtes `/v1` et `/__docagent_token` vers `http://127.0.0.1:8000` grâce au proxy configuré dans [frontend/vite.config.ts](frontend/vite.config.ts).

| Mode | Serveurs lancés | URL à ouvrir | Usage |
|---|---|---|---|
| **Normal** | Backend seul (`python -m docagent.serveur`) servant `frontend/dist` | `http://127.0.0.1:8000/` | Utilisation locale standard et tests complets |
| **Développement** | Backend (`python -m docagent.serveur`) + Vite (`npm run dev`) | URL affichée par Vite (ex. `http://127.0.0.1:5173/`) | Développement de l'interface React |

### Arrêter les serveurs

Dans chaque terminal où un serveur est en cours d'exécution (Backend Uvicorn et, en mode développement, Vite), appuyez sur **`Ctrl + C`** pour arrêter proprement le processus.

---

## 6. Tests et vérifications

### Préalable indispensable

Avant d'exécuter la suite complète de tests Backend, **le build Frontend (`frontend/dist`) doit exister** : le test d'interface dans `tests/test_bloc_d_e.py` vérifie que `GET /` sert bien la page React construite (`<div id="root"></div>`).

```powershell
cd frontend
npm run build
cd ..
```

### Exécuter les 54 tests Backend

Depuis la racine du projet, avec l'environnement virtuel `.venv` activé :

```powershell
pytest -v
```

*(Les tests sont entièrement déterministes et n'effectuent aucun appel réseau vers Gemini ; le SDK est simulé dans les tests d'intégration.)*

### Vérifier le lint et le build Frontend

Depuis le dossier `frontend/` :

```powershell
cd frontend
npm run lint
npm run build
cd ..
```

- `npm run lint` exécute `oxlint` sur le code TypeScript/React.
- `npm run build` exécute la vérification TypeScript (`tsc -b`) puis le bundling de production (`vite build`).

### Résultats de vérification actuels

- **Backend (`pytest -v`)** : **54 tests réussis**.
- **Lint Frontend (`npm run lint`)** : **aucune erreur ni avertissement**.
- **Build Frontend (`npm run build`)** : **réussi**.

---

## 7. Docker

Le projet inclut un [Dockerfile](Dockerfile) multi-étapes (`node:24-alpine` pour construire `frontend/dist`, puis `python:3.14-slim` pour installer le Backend et exécuter `python -m docagent.serveur` sur le port `8000`).

### Construction de l'image

```bash
docker build -t docagent .
```

### Lancement du conteneur

Dans le [Dockerfile](Dockerfile), `DOCAGENT_PUBLIC_MODE=true` est activé par défaut. En mode public, le serveur [src/docagent/serveur.py](src/docagent/serveur.py) exige un chemin de volume persistant (`RAILWAY_VOLUME_MOUNT_PATH`), un chemin SQLite situé dans ce volume (`DOCAGENT_DB_PATH`) ainsi que les origines et hôtes HTTPS autorisés :

```bash
docker run --rm -p 8000:8000 \
  -e DOCAGENT_PUBLIC_MODE=true \
  -e RAILWAY_VOLUME_MOUNT_PATH=/data \
  -e DOCAGENT_DB_PATH=/data/docagent.sqlite3 \
  -e DOCAGENT_ORIGINES_AUTORISEES=https://votre-domaine.example \
  -e DOCAGENT_HOTES_AUTORISES=votre-domaine.example \
  -v docagent_data:/data \
  docagent
```

Pour activer Gemini dans le conteneur, ajoutez `-e GEMINI_API_KEY="votre_cle_api_gemini"` (et éventuellement `-e GEMINI_MODEL="gemini-3.8-flash"`).

> **Remarque :** ces commandes sont déduites directement du [Dockerfile](Dockerfile) et de [src/docagent/serveur.py](src/docagent/serveur.py), mais **n'ont pas été testées** dans un environnement Docker lors de la validation actuelle. Pour un usage local simple, privilégiez l'installation directe décrite aux sections 3 et 5.

---

## 8. Dépannage

### Erreurs courantes d'installation et de démarrage

- **PowerShell bloque l'activation de `.venv` (`Activate.ps1 cannot be loaded`)**  
  Autorisez temporairement l'exécution de scripts dans la session courante :
  ```powershell
  Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
  .\.venv\Scripts\Activate.ps1
  ```
- **`ModuleNotFoundError: No module named 'docagent'` ou `pytest` introuvable**  
  Vérifiez que l'environnement virtuel `.venv` est bien activé et que vous avez exécuté `pip install -e ".[dev]"` depuis la racine du dépôt.
- **Erreur lors de `npm ci`**  
  Vérifiez la version de Node.js (`node -v`) et assurez-vous d'exécuter la commande dans le sous-dossier `frontend/`.

### Port `8000` déjà utilisé

Si le démarrage échoue avec une erreur indiquant que le port `8000` est déjà occupé (`Address already in use` / `WinError 10048`) :

1. Arrêtez l'instance précédente de DocAgent ou le service qui utilise le port `8000`, **ou**
2. Démarrez DocAgent sur un autre port :
   ```powershell
   $env:DOCAGENT_PORT = "8001"
   $env:DOCAGENT_ORIGINE_CLIENT = "http://127.0.0.1:8001"
   python -m docagent.serveur
   ```
   Puis ouvrez `http://127.0.0.1:8001/`.

### Clé Gemini absente ou API indisponible (`503`, `429`, délai dépassé)

- **Clé absente** : comportement normal, DocAgent fonctionne en mode heuristique. Vérifiez `GET /v1/sante` pour consulter la liste des modes actifs (`modes_disponibles`).
- **API indisponible (erreur `503` / surcharge), quota atteint (`429`) ou délai dépassé** : DocAgent bascule automatiquement sur le mode heuristique afin de terminer l'analyse sans erreur bloquante. Si vous souhaitez utiliser Gemini, vérifiez la validité de `GEMINI_API_KEY`, vos quotas sur Google AI Studio et la valeur de `GEMINI_MODEL`, puis réessayez ultérieurement.

### Frontend absent ou non construit

- **Symptôme** : l'interface affichée sur `http://127.0.0.1:8000/` correspond à la page HTML minimale de secours au lieu de l'application React, ou le test `test_interface_locale_securite_et_echappement_m10` échoue.
- **Cause** : le dossier `frontend/dist` est absent ou incomplet.
- **Solution** :
  ```powershell
  cd frontend
  npm ci
  npm run build
  cd ..
  ```
  Relancez ensuite le Backend ou `pytest -v`.

---

## 9. Structure du projet

```text
DocAgent-Public/
├── config/                 # Configuration YAML (règles métier, modèles, paramètres du pipeline)
├── fixtures/               # Jeux de données Markdown utilisés par les tests automatisés
│                           # (demo_docagent.md et e2e_docagent.md)
├── frontend/               # Application Frontend React, TypeScript, Vite et Tailwind CSS
│   ├── public/             # Ressources statiques publiques (icônes)
│   ├── src/                # Composants, pages, espace de travail et client API
│   ├── package.json        # Dépendances et scripts Frontend (dev, build, lint, preview)
│   └── vite.config.ts      # Configuration Vite et proxy de développement vers le Backend
├── src/docagent/           # Code source Backend Python / FastAPI
│   ├── agents/             # Agents heuristiques déterministes (Structurer, Éditeur, Cohérence, Vérificateur)
│   ├── api/                # Application FastAPI, routes /v1 et middleware de sécurité
│   ├── client/             # Page HTML minimale de secours si frontend/dist est absent
│   ├── fournisseur/        # Adaptateur Google Gemini avec validation stricte et repli heuristique
│   ├── ingestion/          # Lecture, validation et normalisation NFC des fichiers TXT/Markdown
│   ├── metriques/          # Fonctions mathématiques pures (distance d'édition, similarités)
│   ├── noyau/              # Schémas Pydantic, chargement de configuration, erreurs et journalisation
│   ├── orchestration/      # Coordination du graphe d'agents, délais et annulation
│   ├── propositions/       # Déduplication, détection de conflits, décisions, diff et application
│   ├── recherche/          # Index de recherche lexicale BM25
│   ├── segmentation/       # Découpage structurel en segments stables
│   ├── stockage/           # Dépôt SQLite persistant et dépôt mémoire pour les tests
│   └── serveur.py          # Point d'entrée Uvicorn (127.0.0.1:8000 en mode local)
├── tests/                  # Suite de 54 tests automatisés Backend (unitaires, API, sécurité, persistance)
├── .dockerignore           # Exclusions lors de la construction de l'image Docker
├── .env.example            # Exemple de variables d'environnement (sans aucun secret)
├── .gitignore              # Règles d'exclusion Git
├── Dockerfile              # Image multi-étapes (build Frontend + exécution Backend)
├── pyproject.toml          # Métadonnées du paquet Python et dépendances
└── README.md               # Documentation d'installation et d'utilisation
```

---

## 10. Intégration dans un projet web externe

### Présentation de l'intégration

DocAgent reste une application autonome, déployée et exécutée indépendamment de tout autre projet. Elle peut être intégrée à différents projets web quel que soit leur domaine (édition, gestion documentaire, back-office métier, plateforme collaborative) en consommant directement son **API REST `/v1`**, sans fusionner le code source de DocAgent avec celui de l'application hôte ni dépendre d'un SDK spécifique.

### Architecture d'intégration

- **Application web hôte** : gère son interface utilisateur, ses utilisateurs et sa logique métier.
- **DocAgent** : assure l'ingestion, la segmentation, la recherche lexicale BM25, l'analyse multi-agents vérifiée, la gestion des propositions, le versionnage et l'export.
- **Communication** : échanges HTTP/JSON (et `multipart/form-data` pour l'import) entre le backend de l'application hôte et les endpoints `/v1` existants de DocAgent.

### Flux d'intégration

1. L'application hôte transmet un document (`.txt` ou `.md`) à DocAgent.
2. L'application hôte déclenche l'analyse multi-agents, qui produit des constats, des propositions vérifiées et une synthèse.
3. L'application hôte récupère l'analyse et les propositions pour les présenter dans son interface.
4. L'utilisateur examine chaque proposition et enregistre sa décision (`accepter`, `refuser` ou `remettre_en_attente`), puis peut simuler le *diff* et appliquer les propositions acceptées pour créer une nouvelle version.
5. Les résultats peuvent être exportés via les formats existants (`md`, `txt` ou `json`).

### Référence technique

#### Formats pris en charge
- **Import** : `.txt` et `.md` (UTF-8).
- **Export** : `md` (Markdown), `txt` (texte brut) et `json` (rapport structuré incluant document, version, dernière analyse et propositions).

#### Authentification et protection CSRF
- **Appels serveur à serveur (recommandé pour une application hôte)** : définir `DOCAGENT_API_KEY` côté DocAgent et transmettre l'en-tête HTTP `X-DocAgent-API-Key` sur chaque requête `/v1/*`. Ce mode fonctionne sans cookie de session ni jeton CSRF et isole les ressources sous un propriétaire dédié (`api_key`).
- **Appels depuis une session navigateur** : les requêtes d'écriture (`POST`, `PUT`, `PATCH`, `DELETE`) exigent l'en-tête CSRF `X-DocAgent-Token` (ainsi que le cookie `docagent_session` en mode public `DOCAGENT_PUBLIC_MODE=true`) et une origine/`Host` autorisés. Aucun jeton ni clé API n'est accepté dans l'URL.

#### Endpoints principaux existants

| Méthode et route | Rôle |
|---|---|
| `GET /v1/sante` | Vérifier l'état du service et les modes disponibles |
| `POST /v1/documents` | Importer un document (`multipart/form-data`, champ `fichier`) |
| `POST /v1/documents/{doc_id}/analyses` | Lancer une analyse (`{"version": 1}`, champ `agents` optionnel) |
| `GET /v1/analyses/{analyse_id}` | Consulter l'état, les tâches, les constats et la synthèse d'une analyse |
| `GET /v1/documents/{doc_id}/propositions` | Lister les propositions (filtres optionnels : `etat`, `agent`, `groupe_conflit`, `version`, `limite`, `curseur`) |
| `POST /v1/propositions/{proposition_id}/decision` | Enregistrer une décision humaine (`accepter`, `refuser`, `remettre_en_attente`) |
| `POST /v1/documents/{doc_id}/applications` | Simuler (`"simulation": true`) ou appliquer (`"simulation": false`) des propositions acceptées |
| `GET /v1/documents/{doc_id}/versions/{version}/export?format=md\|txt\|json` | Exporter une version ou son rapport structuré |
| `POST /v1/documents/{doc_id}/recherche` | Rechercher des passages via l'index BM25 d'une version analysée |

#### Exemple HTTP minimal (backend hôte avec `DOCAGENT_API_KEY`)

```bash
# 1. Importer un document Markdown
curl -X POST http://127.0.0.1:8000/v1/documents \
  -H "X-DocAgent-API-Key: $DOCAGENT_API_KEY" \
  -F "fichier=@note.md;type=text/markdown"

# 2. Lancer l'analyse sur la version 1 (remplacer <doc_id> par l'identifiant retourne)
curl -X POST http://127.0.0.1:8000/v1/documents/<doc_id>/analyses \
  -H "X-DocAgent-API-Key: $DOCAGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"version": 1}'

# 3. Recuperer les propositions et enregistrer une decision humaine
curl http://127.0.0.1:8000/v1/documents/<doc_id>/propositions \
  -H "X-DocAgent-API-Key: $DOCAGENT_API_KEY"

curl -X POST http://127.0.0.1:8000/v1/propositions/<proposition_id>/decision \
  -H "X-DocAgent-API-Key: $DOCAGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"decision": "accepter"}'

# 4. Exporter le rapport structure JSON de la version 1
curl "http://127.0.0.1:8000/v1/documents/<doc_id>/versions/1/export?format=json" \
  -H "X-DocAgent-API-Key: $DOCAGENT_API_KEY"
```

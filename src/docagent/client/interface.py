"""Generation de la page web locale mono-fichier avec echappement strict (M-10, C5)."""

import json


def construire_page_html(jeton_session: str, nonce_csp: str | None = None) -> str:
    """Produit le HTML local avec jeton en memoire JS hors URL (DEC-116) et pagination."""
    jeton_json: str = (
        json.dumps(jeton_session)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    attribut_nonce: str = f' nonce="{nonce_csp}"' if nonce_csp else ""
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>DocAgent — Revue humaine locale</title>
  <style{attribut_nonce}>
    body {{ font-family: system-ui, sans-serif; max-width: 1140px; margin: 24px auto; padding: 0 16px; color: #1f2937; background: #f8fafc; }}
    h1, h2, h3 {{ color: #0f172a; }}
    .carte {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    .grille {{ display: grid; grid-template-columns: 1fr 1.25fr; gap: 16px; }}
    @media (max-width: 860px) {{ .grille {{ grid-template-columns: 1fr; }} }}
    .barre-outils {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 10px; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #e2e8f0; margin-right: 6px; margin-bottom: 4px; }}
    .badge-heur {{ background: #fef3c7; color: #92400e; }}
    .badge-struct {{ background: #e0e7ff; color: #3730a3; }}
    .badge-alerte {{ background: #fee2e2; color: #991b1b; }}
    .badge-acceptee {{ background: #dcfce7; color: #166534; }}
    .badge-refusee {{ background: #f1f5f9; color: #475569; }}
    .badge-ecartee {{ background: #fae8ff; color: #86198f; }}
    .badge-obsolete {{ background: #ffedd5; color: #9a3412; }}
    button {{ padding: 6px 12px; border: 1px solid #334155; border-radius: 6px; background: #0f172a; color: #fff; cursor: pointer; margin-right: 4px; }}
    button.sec {{ background: #fff; color: #0f172a; }}
    button:disabled {{ opacity: 0.45; cursor: not-allowed; }}
    select, input[type="text"] {{ padding: 5px 8px; border: 1px solid #94a3b8; border-radius: 6px; background: #fff; color: #0f172a; }}
    pre {{ background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 6px; overflow-x: auto; white-space: pre-wrap; }}
    .item {{ border-top: 1px solid #e2e8f0; padding: 10px 0; }}
    .preuves-bloc {{ background: #f8fafc; border-left: 3px solid #64748b; padding: 6px 10px; margin: 6px 0; font-size: 13px; }}
    .rapport-item {{ padding: 6px 8px; border-radius: 6px; margin-bottom: 6px; font-size: 13px; }}
    .rapport-ok {{ background: #dcfce7; color: #14532d; }}
    .rapport-refus {{ background: #fee2e2; color: #7f1d1d; }}
    .erreur {{ color: #b91c1c; font-weight: 600; }}
    .ok {{ color: #15803d; font-weight: 600; }}
    .note-secondaire {{ font-size: 13px; color: #475569; }}
  </style>
</head>
<body>
  <h1>DocAgent — Assistant documentaire (local 127.0.0.1)</h1>
  <p>Principe : <strong>le systeme propose, l'humain decide.</strong> Aucune modification n'est appliquee automatiquement.</p>
  <div id="statut" class="carte">Initialisation...</div>

  <div class="carte">
    <h2>1. Importer un document (.txt ou .md)</h2>
    <div class="barre-outils">
      <input type="file" id="fichier" accept=".txt,.md" />
      <button id="btn-importer" type="button">Importer</button>
      <button id="btn-analyser" type="button" disabled>Lancer l'analyse heuristique</button>
      <span id="info-doc" class="note-secondaire"></span>
    </div>
    <div id="avertissements-doc" class="note-secondaire"></div>
  </div>

  <div class="grille">
    <div class="carte">
      <h2>2. Constats et preuves</h2>
      <div id="liste-constats">Aucun constat pour le moment.</div>
      <h3>Recherche BM25 (version analysee)</h3>
      <div class="barre-outils">
        <input type="text" id="champ-recherche" placeholder="Ex. budget euros" />
        <button id="btn-rechercher" type="button" class="sec" disabled>Rechercher</button>
      </div>
      <div id="resultats-recherche"></div>
    </div>

    <div class="carte">
      <h2>3. Propositions (validation humaine)</h2>
      <div class="barre-outils">
        <label for="filtre-etat" class="note-secondaire">Etat :</label>
        <select id="filtre-etat" disabled>
          <option value="">Tous les etats</option>
          <option value="en_attente">en_attente</option>
          <option value="acceptee">acceptee</option>
          <option value="refusee">refusee</option>
          <option value="ecartee_par_verification">ecartee_par_verification</option>
          <option value="obsolete">obsolete</option>
          <option value="appliquee">appliquee</option>
        </select>
        <label for="filtre-agent" class="note-secondaire">Agent :</label>
        <select id="filtre-agent" disabled>
          <option value="">Tous les agents</option>
          <option value="structurer">structurer</option>
          <option value="editeur">editeur</option>
          <option value="coherence">coherence</option>
        </select>
        <label for="taille-page" class="note-secondaire">Par page :</label>
        <select id="taille-page" disabled>
          <option value="10">10</option>
          <option value="25">25</option>
          <option value="50" selected>50</option>
        </select>
      </div>

      <div class="barre-outils">
        <button id="btn-page-prec" type="button" class="sec" disabled>Page precedente</button>
        <span id="info-pagination" class="note-secondaire">Page 1</span>
        <button id="btn-page-suiv" type="button" class="sec" disabled>Page suivante</button>
        <button id="btn-tout-charger" type="button" class="sec" disabled>Tout afficher</button>
      </div>

      <div class="barre-outils">
        <button id="btn-simuler" type="button" class="sec" disabled>Simuler le diff (acceptees)</button>
        <button id="btn-appliquer" type="button" disabled>Appliquer les acceptees</button>
      </div>

      <div id="zone-rapport-application"></div>
      <div id="liste-propositions">Aucune proposition pour le moment.</div>
    </div>
  </div>

  <div class="carte">
    <h2>4. Apercu du diff et contenu de la version courante</h2>
    <pre id="zone-diff">(Aucune simulation ou application)</pre>
    <pre id="zone-version">(Aucun document charge)</pre>
  </div>

<script{attribut_nonce}>
(() => {{
  "use strict";
  // Jeton de session local transmis uniquement en memoire JS, jamais dans une URL (DEC-116)
  const JETON_SESSION = {jeton_json};
  const ENTETE_JETON = "X-DocAgent-Token";

  const EXPLICATIONS_CODES_REFUS = {{
    NON_ACCEPTEE: "Proposition non acceptee par l'utilisateur.",
    PORTEE_NON_APPLICABLE: "Proposition structurelle consultative (application automatique non disponible dans la version actuelle).",
    CHEVAUCHEMENT: "Chevauchement de plage avec une autre proposition retenue.",
    CIBLE_AMBIGUE: "Extrait original present plusieurs fois dans le segment cible.",
    EXTRAIT_INTROUVABLE: "Extrait original introuvable dans le segment cible.",
    CIBLE_OBSOLETE: "Segment cible introuvable ou obsolete.",
    VERSION_BASE_DIFFERENTE: "Proposition rattachee a une version anterieure.",
    CORRESPONDANCE_INCERTAINE: "Correspondance Unicode vers le texte source incertaine."
  }};

  let docCourant = null;
  let propositionsPage = [];
  let pileCurseurs = [null];
  let indexPage = 0;
  let curseurSuivant = null;
  let modeToutAffiche = false;

  const elStatut = document.getElementById("statut");
  const elInfoDoc = document.getElementById("info-doc");
  const elAvertDoc = document.getElementById("avertissements-doc");
  const elConstats = document.getElementById("liste-constats");
  const elProps = document.getElementById("liste-propositions");
  const elRapportApp = document.getElementById("zone-rapport-application");
  const elDiff = document.getElementById("zone-diff");
  const elVersion = document.getElementById("zone-version");
  const elRechRes = document.getElementById("resultats-recherche");
  const elFiltreEtat = document.getElementById("filtre-etat");
  const elFiltreAgent = document.getElementById("filtre-agent");
  const elTaillePage = document.getElementById("taille-page");
  const elInfoPagination = document.getElementById("info-pagination");
  const btnPagePrec = document.getElementById("btn-page-prec");
  const btnPageSuiv = document.getElementById("btn-page-suiv");
  const btnToutCharger = document.getElementById("btn-tout-charger");

  function afficherMessage(texte, classe) {{
    elStatut.textContent = texte;
    elStatut.className = "carte " + (classe || "");
  }}

  class ErreurApi extends Error {{
    constructor(message, statut, code, details) {{
      super(message);
      this.statut = statut;
      this.code = code;
      this.details = details || [];
    }}
  }}

  async function appelerApi(chemin, options = {{}}) {{
    const entetes = Object.assign({{}}, options.headers || {{}});
    if (options.method && options.method !== "GET") {{
      entetes[ENTETE_JETON] = JETON_SESSION;
    }}
    const rep = await fetch(chemin, Object.assign({{}}, options, {{ headers: entetes }}));
    if (rep.status === 204) return null;
    const corps = await rep.json();
    if (!rep.ok) {{
      const code = (corps && corps.erreur) ? corps.erreur.code : `HTTP_${{rep.status}}`;
      const msg = (corps && corps.erreur) ? `${{corps.erreur.code}} : ${{corps.erreur.message}}` : `HTTP ${{rep.status}}`;
      const details = (corps && corps.erreur && Array.isArray(corps.erreur.details)) ? corps.erreur.details : [];
      throw new ErreurApi(msg, rep.status, code, details);
    }}
    return corps;
  }}

  function construireQueryPropositions(limite, curseur, etatForce) {{
    const params = new URLSearchParams();
    params.set("limite", String(limite));
    const etatVal = etatForce !== undefined ? etatForce : elFiltreEtat.value;
    if (etatVal) params.set("etat", etatVal);
    if (elFiltreAgent.value) params.set("agent", elFiltreAgent.value);
    if (curseur) params.set("curseur", curseur);
    return params.toString();
  }}

  async function chargerVersion() {{
    if (!docCourant) return;
    const ver = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/versions/${{docCourant.version_courante}}`);
    elVersion.textContent = `Version ${{ver.version}} (hash ${{ver.hash.slice(0, 12)}}${{ver.est_structurelle ? ", structurelle" : ""}})\\n\\n${{ver.contenu || ""}}`;
    elInfoDoc.textContent = `Document ${{docCourant.doc_id}} — v${{docCourant.version_courante}}`;
    const averts = docCourant.avertissements || [];
    elAvertDoc.textContent = averts.length ? `Avertissements d'import : ${{averts.join(", ")}}` : "";
  }}

  function rendreConstats(constats) {{
    elConstats.textContent = "";
    if (!constats || constats.length === 0) {{
      elConstats.textContent = "Aucun constat.";
      return;
    }}
    for (const c of constats) {{
      const div = document.createElement("div");
      div.className = "item";
      const p = document.createElement("p");
      p.textContent = `[${{c.agent_emetteur}}] ${{c.description}}`;
      div.appendChild(p);
      for (const pr of (c.preuves || [])) {{
        const blocPr = document.createElement("div");
        blocPr.className = "preuves-bloc";
        blocPr.textContent = `Preuve (${{pr.segment_id}}, rang=${{pr.rang_lexical ?? "n/a"}}, score=${{pr.score_fusion}}) : ${{pr.extrait}}`;
        div.appendChild(blocPr);
      }}
      elConstats.appendChild(div);
    }}
  }}

  function classeBadgeEtat(etat) {{
    if (etat === "acceptee" || etat === "appliquee") return "badge badge-acceptee";
    if (etat === "refusee") return "badge badge-refusee";
    if (etat === "ecartee_par_verification") return "badge badge-ecartee";
    if (etat === "obsolete") return "badge badge-obsolete";
    return "badge";
  }}

  function mettreAJourControlesPagination() {{
    if (!docCourant) {{
      btnPagePrec.disabled = true;
      btnPageSuiv.disabled = true;
      btnToutCharger.disabled = true;
      elInfoPagination.textContent = "Page 1";
      return;
    }}
    if (modeToutAffiche) {{
      btnPagePrec.disabled = true;
      btnPageSuiv.disabled = true;
      btnToutCharger.disabled = true;
      elInfoPagination.textContent = `Toutes les pages affichees (${{propositionsPage.length}} proposition(s))`;
    }} else {{
      btnPagePrec.disabled = indexPage <= 0;
      btnPageSuiv.disabled = !curseurSuivant;
      btnToutCharger.disabled = !curseurSuivant && indexPage === 0;
      elInfoPagination.textContent = `Page ${{indexPage + 1}} (${{propositionsPage.length}} affichee(s)${{curseurSuivant ? ", suite disponible" : ""}})`;
    }}
  }}

  function rendreRapportApplication(entreesRapport) {{
    elRapportApp.textContent = "";
    if (!entreesRapport || !entreesRapport.length) return;
    const titre = document.createElement("h3");
    titre.textContent = "Diagnostic d'applicabilite par proposition";
    elRapportApp.appendChild(titre);

    for (const r of entreesRapport) {{
      const ligne = document.createElement("div");
      if (r.applicable) {{
        ligne.className = "rapport-item rapport-ok";
        ligne.textContent = `${{r.proposition_id}} : applicable.`;
      }} else {{
        ligne.className = "rapport-item rapport-refus";
        const codes = r.codes_refus || [];
        const detailsCodes = codes
          .map((c) => EXPLICATIONS_CODES_REFUS[c] ? `${{c}} (${{EXPLICATIONS_CODES_REFUS[c]}})` : c)
          .join(" ; ");
        ligne.textContent = `${{r.proposition_id}} : refusee — ${{detailsCodes || "motif non specifie"}}`;
      }}
      elRapportApp.appendChild(ligne);
    }}
  }}

  function rendrePropositions() {{
    elProps.textContent = "";
    mettreAJourControlesPagination();
    if (!propositionsPage.length) {{
      elProps.textContent = "Aucune proposition pour ces criteres.";
      return;
    }}
    for (const prop of propositionsPage) {{
      const div = document.createElement("div");
      div.className = "item";
      div.dataset.propositionId = prop.proposition_id;

      const meta = document.createElement("div");
      const badges = [
        [prop.proposition_id, "badge"],
        [prop.etat, classeBadgeEtat(prop.etat)],
        [prop.portee, prop.portee === "structurelle" ? "badge badge-struct" : "badge"],
        [prop.categorie, "badge"],
        [prop.gravite, "badge"],
        [prop.mode_traitement, "badge badge-heur"],
        [prop.agent_emetteur, "badge"],
      ];
      if (prop.groupe_conflit) {{
        badges.push([`conflit:${{prop.groupe_conflit}}`, "badge badge-alerte"]);
      }}
      for (const [txt, cls] of badges) {{
        const sp = document.createElement("span");
        sp.className = cls;
        sp.textContent = txt;
        meta.appendChild(sp);
      }}
      for (const dr of (prop.drapeaux_revue || [])) {{
        const sp = document.createElement("span");
        sp.className = "badge badge-alerte";
        sp.textContent = dr;
        meta.appendChild(sp);
      }}
      div.appendChild(meta);

      const corps = document.createElement("p");
      if (prop.portee === "textuelle") {{
        corps.textContent = `Remplacer "${{prop.extrait_original}}" par "${{prop.texte_propose}}" — ${{prop.justification}}`;
      }} else {{
        const op = prop.detail_structurel ? prop.detail_structurel.operation : "structure";
        corps.textContent = `[Consultatif / ${{op}}] ${{prop.texte_propose}} — ${{prop.justification}}`;
      }}
      div.appendChild(corps);

      if (prop.historique && prop.historique.length > 0) {{
        const dernier = prop.historique[prop.historique.length - 1];
        const infoHist = document.createElement("div");
        infoHist.className = "note-secondaire";
        infoHist.textContent = `Dernier etat : ${{dernier.etat}} (${{dernier.motif}})`;
        div.appendChild(infoHist);
      }}

      if (prop.preuves && prop.preuves.length > 0) {{
        for (const pr of prop.preuves) {{
          const blocPr = document.createElement("div");
          blocPr.className = "preuves-bloc";
          blocPr.textContent = `Preuve (${{pr.segment_id}}, rang=${{pr.rang_lexical ?? "n/a"}}, score=${{pr.score_fusion}}) : ${{pr.extrait}}`;
          div.appendChild(blocPr);
        }}
      }}

      const actions = document.createElement("div");
      const btnAcc = document.createElement("button");
      btnAcc.type = "button";
      btnAcc.textContent = "Accepter";
      btnAcc.disabled = prop.etat !== "en_attente";
      btnAcc.onclick = () => decider(prop.proposition_id, "accepter");

      const btnRef = document.createElement("button");
      btnRef.type = "button";
      btnRef.className = "sec";
      btnRef.textContent = "Refuser";
      btnRef.disabled = prop.etat !== "en_attente";
      btnRef.onclick = () => decider(prop.proposition_id, "refuser");

      const btnRem = document.createElement("button");
      btnRem.type = "button";
      btnRem.className = "sec";
      btnRem.textContent = "Remettre en attente";
      btnRem.disabled = prop.etat !== "acceptee";
      btnRem.onclick = () => decider(prop.proposition_id, "remettre_en_attente");

      actions.append(btnAcc, btnRef, btnRem);
      div.appendChild(actions);
      elProps.appendChild(div);
    }}
  }}

  async function chargerPageCourante() {{
    if (!docCourant) return;
    if (modeToutAffiche) {{
      await chargerToutesLesPropositions();
      return;
    }}
    const limite = parseInt(elTaillePage.value, 10) || 50;
    const curseur = pileCurseurs[indexPage] || null;
    const qs = construireQueryPropositions(limite, curseur);
    try {{
      const res = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/propositions?${{qs}}`);
      propositionsPage = res.elements || [];
      curseurSuivant = res.suivant || null;
      rendrePropositions();
    }} catch (err) {{
      // Si le curseur a expire suite a un changement de liste, retour propre a la page 1
      if (err.code === "CURSEUR_INVALIDE" && indexPage > 0) {{
        reinitialiserPagination();
        await chargerPageCourante();
        return;
      }}
      throw err;
    }}
  }}

  function reinitialiserPagination() {{
    pileCurseurs = [null];
    indexPage = 0;
    curseurSuivant = null;
    modeToutAffiche = false;
  }}

  async function chargerToutesLesPropositions() {{
    if (!docCourant) return;
    const cumul = [];
    let curseur = null;
    do {{
      const qs = construireQueryPropositions(50, curseur);
      const res = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/propositions?${{qs}}`);
      for (const el of (res.elements || [])) cumul.push(el);
      curseur = res.suivant || null;
    }} while (curseur);
    modeToutAffiche = true;
    curseurSuivant = null;
    propositionsPage = cumul;
    rendrePropositions();
  }}

  async function collecterToutesPropositionsAcceptees() {{
    if (!docCourant) return [];
    const acceptees = [];
    let curseur = null;
    do {{
      const params = new URLSearchParams({{ etat: "acceptee", limite: "50" }});
      if (curseur) params.set("curseur", curseur);
      const res = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/propositions?${{params.toString()}}`);
      for (const el of (res.elements || [])) acceptees.push(el);
      curseur = res.suivant || null;
    }} while (curseur);
    return acceptees;
  }}

  function afficherDiff(diffObj) {{
    if (!diffObj || !diffObj.blocs || !diffObj.blocs.length) {{
      elDiff.textContent = "(Aucune difference a afficher)";
      return;
    }}
    elDiff.textContent = diffObj.blocs
      .map((b) => `[${{b.type}}]\\n- ${{b.avant}}\\n+ ${{b.apres}}`)
      .join("\\n\\n");
  }}

  async function decider(propId, decision) {{
    try {{
      await appelerApi(`/v1/propositions/${{encodeURIComponent(propId)}}/decision`, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ decision }}),
      }});
      await chargerPageCourante();
      afficherMessage(`Decision "${{decision}}" enregistree pour ${{propId}}.`, "ok");
    }} catch (err) {{
      afficherMessage(err.message, "erreur");
    }}
  }}

  elFiltreEtat.onchange = async () => {{
    reinitialiserPagination();
    await chargerPageCourante();
  }};

  elFiltreAgent.onchange = async () => {{
    reinitialiserPagination();
    await chargerPageCourante();
  }};

  elTaillePage.onchange = async () => {{
    reinitialiserPagination();
    await chargerPageCourante();
  }};

  btnPagePrec.onclick = async () => {{
    if (indexPage <= 0) return;
    indexPage -= 1;
    await chargerPageCourante();
  }};

  btnPageSuiv.onclick = async () => {{
    if (!curseurSuivant) return;
    if (pileCurseurs.length <= indexPage + 1) {{
      pileCurseurs.push(curseurSuivant);
    }} else {{
      pileCurseurs[indexPage + 1] = curseurSuivant;
    }}
    indexPage += 1;
    await chargerPageCourante();
  }};

  btnToutCharger.onclick = async () => {{
    try {{
      await chargerToutesLesPropositions();
      afficherMessage(`Ensemble des propositions charge (${{propositionsPage.length}}).`, "ok");
    }} catch (err) {{
      afficherMessage(err.message, "erreur");
    }}
  }};

  document.getElementById("btn-importer").onclick = async () => {{
    const input = document.getElementById("fichier");
    if (!input.files.length) {{
      afficherMessage("Selectionnez un fichier .txt ou .md.", "erreur");
      return;
    }}
    const form = new FormData();
    form.append("fichier", input.files[0]);
    try {{
      docCourant = await appelerApi("/v1/documents", {{ method: "POST", body: form }});
      document.getElementById("btn-analyser").disabled = false;
      document.getElementById("btn-rechercher").disabled = false;
      document.getElementById("btn-simuler").disabled = false;
      document.getElementById("btn-appliquer").disabled = false;
      elFiltreEtat.disabled = false;
      elFiltreAgent.disabled = false;
      elTaillePage.disabled = false;
      elFiltreEtat.value = "";
      elFiltreAgent.value = "";
      reinitialiserPagination();
      elRapportApp.textContent = "";
      await chargerVersion();
      await chargerPageCourante();
      rendreConstats([]);
      elRechRes.textContent = "";
      elDiff.textContent = "(Aucune simulation ou application)";
      afficherMessage("Document importe avec succes (non encore indexe).", "ok");
    }} catch (err) {{
      afficherMessage(err.message, "erreur");
    }}
  }};

  document.getElementById("btn-analyser").onclick = async () => {{
    if (!docCourant) return;
    try {{
      const ana = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/analyses`, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ version: docCourant.version_courante }}),
      }});
      rendreConstats(ana.constats || []);
      reinitialiserPagination();
      await chargerPageCourante();
      afficherMessage(
        `Analyse ${{ana.etat}} (${{ana.mode_traitement}}) : ${{ana.propositions_emises}} nouvelle(s) proposition(s).`,
        "ok"
      );
    }} catch (err) {{
      afficherMessage(err.message, "erreur");
    }}
  }};

  document.getElementById("btn-rechercher").onclick = async () => {{
    if (!docCourant) return;
    const q = document.getElementById("champ-recherche").value.trim();
    if (!q) return;
    try {{
      const res = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/recherche`, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ requete: q, version: docCourant.version_courante }}),
      }});
      elRechRes.textContent = "";
      for (const el of res.elements) {{
        const d = document.createElement("div");
        d.className = "item";
        d.textContent = `#${{el.rang_lexical}} (${{el.segment_id}}, score=${{el.score_fusion}}) : ${{el.extrait}}`;
        elRechRes.appendChild(d);
      }}
      if (!res.elements.length) elRechRes.textContent = "Aucun segment correspondant.";
    }} catch (err) {{
      afficherMessage(err.message, "erreur");
    }}
  }};

  async function executerApplication(simulationDemandee) {{
    if (!docCourant) return;
    try {{
      const acceptees = await collecterToutesPropositionsAcceptees();
      const tousIds = acceptees.map((p) => p.proposition_id);
      if (!tousIds.length) {{
        elRapportApp.textContent = "";
        afficherMessage("Aucune proposition acceptee a traiter.", "erreur");
        return;
      }}

      // 1. Diagnostic complet via simulation sur toutes les propositions acceptees
      const diag = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/applications`, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          version_attendue: docCourant.version_courante,
          propositions: tousIds,
          simulation: true,
        }}),
      }});

      const rapportComplet = diag.rapport || [];
      rendreRapportApplication(rapportComplet);

      const idsApplicables = rapportComplet
        .filter((r) => r.applicable)
        .map((r) => r.proposition_id);
      const nbRefusees = rapportComplet.length - idsApplicables.length;

      if (idsApplicables.length === 0) {{
        elDiff.textContent = "(Aucune modification applicable : consultez les codes de refus ci-dessus)";
        afficherMessage(
          `Aucune proposition applicable (${{nbRefusees}} refus individuel(s) explique(s)).`,
          "erreur"
        );
        return;
      }}

      // 2. Si le lot etait mixte, previsualiser le diff exact du sous-ensemble applicable
      let diffPrevisualise = diag.diff;
      if (!diag.applicable && idsApplicables.length > 0) {{
        const simuApplicable = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/applications`, {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{
            version_attendue: docCourant.version_courante,
            propositions: idsApplicables,
            simulation: true,
          }}),
        }});
        diffPrevisualise = simuApplicable.diff;
      }}
      afficherDiff(diffPrevisualise);

      if (simulationDemandee) {{
        const msgSimu = nbRefusees > 0
          ? `Simulation : ${{idsApplicables.length}} applicable(s), ${{nbRefusees}} refus individuel(s) signale(s).`
          : `Simulation applicable (${{idsApplicables.length}} proposition(s)).`;
        afficherMessage(msgSimu, "ok");
        return;
      }}

      // 3. Application explicite des seules propositions applicables validees
      const resApp = await appelerApi(`/v1/documents/${{encodeURIComponent(docCourant.doc_id)}}/applications`, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          version_attendue: docCourant.version_courante,
          propositions: idsApplicables,
          simulation: false,
        }}),
      }});

      afficherDiff(resApp.diff);
      if (resApp.nouvelle_version) {{
        docCourant.version_courante = resApp.nouvelle_version;
        reinitialiserPagination();
        await chargerVersion();
        await chargerPageCourante();
        const suffixe = nbRefusees > 0
          ? ` (${{idsApplicables.length}} appliquee(s), ${{nbRefusees}} non applicable(s) conservee(s) avec codes de refus).`
          : ` (${{idsApplicables.length}} appliquee(s) ; nouvelle analyse requise avant recherche).`;
        afficherMessage(`Nouvelle version v${{resApp.nouvelle_version}} creee${{suffixe}}`, "ok");
      }}
    }} catch (err) {{
      if (err.details && err.details.length) {{
        rendreRapportApplication(err.details);
      }}
      afficherMessage(err.message, "erreur");
    }}
  }}

  document.getElementById("btn-simuler").onclick = () => executerApplication(true);
  document.getElementById("btn-appliquer").onclick = () => executerApplication(false);

  appelerApi("/v1/sante")
    .then((s) => afficherMessage(`Service pret (${{s.statut}}) — modes : ${{s.modes_disponibles.join(", ")}}`, "ok"))
    .catch((e) => afficherMessage(e.message, "erreur"));
}})();
</script>
</body>
</html>
"""

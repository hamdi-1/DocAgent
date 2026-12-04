export type Document = {
  doc_id: string
  version_courante: number
  format_origine: 'txt' | 'md'
  titre: string | null
  cree_le: string
  langue: string | null
  avertissements: string[]
}

export type NoeudSection = {
  titre: string
  niveau: number
  chemin_section: string[]
}

export type Version = {
  doc_id: string
  version: number
  cree_le: string
  hash: string
  est_structurelle: boolean
  hierarchie: NoeudSection[]
  contenu?: string | null
}

export type Segment = {
  segment_id: string
  doc_id: string
  version: number
  chemin_section: string[]
  ordre: number
  texte: string
  hash_contenu: string
  position_source: {
    debut: number
    fin: number
    paragraphe: number | null
  }
}

export type Proof = {
  segment_id: string
  extrait: string
  rang_dense: number | null
  rang_lexical: number | null
  score_fusion: number
}

export type Finding = {
  constat_id: string
  agent_emetteur: string
  description: string
  preuves: Proof[]
  propositions_liees: string[]
}

export type TacheAnalyse = {
  nom: string
  etat: 'en_attente' | 'en_cours' | 'terminee' | 'echec' | 'annulee' | 'ignoree'
  mode_traitement: 'complet' | 'heuristique'
  erreur: Record<string, unknown> | null
}

export type Analyse = {
  analyse_id: string
  doc_id: string
  version: number
  etat:
    | 'en_attente'
    | 'en_cours'
    | 'terminee'
    | 'terminee_avec_erreurs_partielles'
    | 'annulee'
    | 'echouee'
  mode_traitement: 'complet' | 'heuristique'
  taches: TacheAnalyse[]
  propositions_emises: number
  constats: Finding[]
  synthese?: string | null
  bornes_atteintes: string[]
  debut: string
  fin: string | null
}

export type DetailStructurel = {
  operation:
    | 'fusion'
    | 'scission'
    | 'deplacement'
    | 'ajout_section'
    | 'suppression_section'
    | 'changement_niveau_titre'
  segments_cibles: string[]
  chemin_section_cible: string[] | null
  apercu_structure: string
}

export type EntreeHistorique = {
  etat: string
  motif: string
  horodatage: string
  acteur: 'agent' | 'verificateur' | 'utilisateur' | 'systeme'
}

export type EtatProposition =
  | 'en_attente'
  | 'acceptee'
  | 'refusee'
  | 'obsolete'
  | 'appliquee'
  | 'ecartee_par_verification'

export type Proposition = {
  proposition_id: string
  doc_id: string
  version_base: number
  segment_id: string | null
  extrait_original: string | null
  position_extrait: { debut: number; fin: number } | null
  texte_propose: string
  detail_structurel: DetailStructurel | null
  justification: string
  categorie: string
  gravite: 'information' | 'mineure' | 'majeure' | 'critique'
  portee: 'textuelle' | 'structurelle'
  preuves: Proof[]
  niveau_confiance: 'faible' | 'moyenne' | 'elevee'
  agent_emetteur: string
  mode_traitement: 'complet' | 'heuristique'
  groupe_conflit: string | null
  drapeaux_revue: string[]
  etat: EtatProposition
  historique: EntreeHistorique[]
}

export type GroupeConflit = {
  groupe_id: string
  type: 'recouvrement_textuel' | 'conflit_structurel' | 'doublon'
  propositions: string[]
  recommandation: {
    option_privilegiee: string | null
    ordre_suggere: string[]
    motif: string
  } | null
}

export type BlocDiff = {
  type: 'egal' | 'ajout' | 'suppression' | 'remplacement'
  segment_id: string | null
  avant: string
  apres: string
}

export type Diff = {
  version_source: number
  version_cible: number | null
  blocs: BlocDiff[]
}

export type Paginated<T> = {
  elements: T[]
  suivant: string | null
}

export type SearchResult = {
  version: number
  mode_traitement: 'complet' | 'heuristique'
  elements: Proof[]
}

export type ApplyResult = {
  simulation: boolean
  applicable: boolean
  rapport: {
    proposition_id: string
    applicable: boolean
    codes_refus: string[]
  }[]
  diff: Diff | null
  nouvelle_version: number | null
}

export type Sante = {
  statut: 'ok' | 'degrade'
  modes_disponibles: string[]
  horodatage: string
}

export class ApiError extends Error {
  public readonly status: number
  public readonly code: string
  public readonly details: unknown[]

  constructor(status: number, code: string, message: string, details: unknown[] = []) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

const rawApiBase = (
  import.meta.env.VITE_API_BASE_URL ??
  import.meta.env.VITE_API_BASE ??
  ''
).trim()

const apiBase = rawApiBase.replace(/\/$/, '')
const tokenPath = import.meta.env.DEV && !apiBase ? '/__docagent_token' : '/'

export function getApiBaseDisplay(): string {
  if (apiBase) return apiBase
  return typeof window !== 'undefined' ? `${window.location.origin} (même origine)` : 'Même origine'
}

export function isExplicitApiBaseConfigured(): boolean {
  return Boolean(apiBase)
}

let sessionToken: string | null = null
let tokenPromise: Promise<string> | null = null

type ApiPayload = {
  erreur?: {
    code?: string
    message?: string
    details?: unknown[]
  }
}

async function lirePayload(response: Response): Promise<ApiPayload> {
  const texte = await response.text()
  if (!texte) return {}
  try {
    return JSON.parse(texte) as ApiPayload
  } catch {
    return {}
  }
}

async function getSessionToken(forceRefresh = false): Promise<string> {
  if (forceRefresh) {
    sessionToken = null
  }
  if (sessionToken) return sessionToken
  if (!tokenPromise) {
    tokenPromise = fetch(`${apiBase}${tokenPath}`, {
      headers: { Accept: 'text/html' },
    })
      .catch(() => {
        throw new ApiError(
          0,
          'RESEAU_INDISPONIBLE',
          'Impossible de joindre le service DocAgent. Vérifiez que le backend est démarré et accessible.',
        )
      })
      .then(async (response) => {
        if (!response.ok) {
          const payload = await lirePayload(response)
          throw new ApiError(
            response.status,
            payload.erreur?.code || `HTTP_${response.status}`,
            payload.erreur?.message || 'Le serveur refuse la récupération du jeton de session.',
            payload.erreur?.details,
          )
        }
        const html = await response.text()
        const match = html.match(/const JETON_SESSION = ("(?:\\.|[^"\\])*")/)
        if (!match?.[1]) {
          throw new ApiError(
            0,
            'JETON_ABSENT',
            'Le jeton de session n’a pas été injecté par le serveur.',
          )
        }
        sessionToken = JSON.parse(match[1]) as string
        return sessionToken
      })
      .finally(() => {
        tokenPromise = null
      })
  }
  return tokenPromise
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retryOnAuthError = true,
): Promise<T> {
  const method = (options.method || 'GET').toUpperCase()
  const headers = new Headers(options.headers)
  if (method !== 'GET' && method !== 'HEAD') {
    headers.set('X-DocAgent-Token', await getSessionToken())
  }
  if (options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${apiBase}${path}`, { ...options, headers })
  } catch {
    throw new ApiError(
      0,
      'RESEAU_INDISPONIBLE',
      'Impossible de joindre le service DocAgent. Vérifiez que le backend est démarré et accessible.',
    )
  }

  if (retryOnAuthError) {
    if (response.status === 401) {
      await getSessionToken(true)
      return request<T>(path, options, false)
    }
    if (method !== 'GET' && method !== 'HEAD' && response.status === 403) {
      sessionToken = null
      return request<T>(path, options, false)
    }
  }

  if (response.status === 204) return undefined as T

  const payload = await lirePayload(response)
  if (!response.ok) {
    const message =
      payload.erreur?.message ||
      (response.status === 502 || response.status === 504
        ? 'Le backend DocAgent est actuellement inaccessible.'
        : 'La requête a échoué.')
    throw new ApiError(
      response.status,
      payload.erreur?.code || `HTTP_${response.status}`,
      message,
      payload.erreur?.details,
    )
  }
  return payload as T
}

function validerResultatApplication(payload: unknown): ApplyResult {
  if (!payload || typeof payload !== 'object') {
    throw new ApiError(0, 'REPONSE_INVALIDE', 'Réponse d’application invalide.')
  }
  const result = payload as Partial<ApplyResult>
  const rapportValide =
    Array.isArray(result.rapport) &&
    result.rapport.every(
      (item) =>
        item &&
        typeof item.proposition_id === 'string' &&
        typeof item.applicable === 'boolean' &&
        Array.isArray(item.codes_refus) &&
        item.codes_refus.every((code) => typeof code === 'string'),
    )
  const diffValide =
    result.diff === null ||
    (Boolean(result.diff) &&
      Number.isInteger(result.diff?.version_source) &&
      Array.isArray(result.diff?.blocs) &&
      result.diff.blocs.every(
        (bloc) =>
          bloc &&
          typeof bloc.type === 'string' &&
          typeof bloc.avant === 'string' &&
          typeof bloc.apres === 'string',
      ))
  if (
    typeof result.simulation !== 'boolean' ||
    typeof result.applicable !== 'boolean' ||
    !rapportValide ||
    !diffValide ||
    !(result.nouvelle_version === null || Number.isInteger(result.nouvelle_version))
  ) {
    throw new ApiError(0, 'REPONSE_INVALIDE', 'Réponse d’application invalide.')
  }
  return result as ApplyResult
}

export const api = {
  getHealth: () => request<Sante>('/v1/sante'),

  listDocuments: (cursor?: string) => {
    const params = new URLSearchParams({ limite: '100' })
    if (cursor) params.set('curseur', cursor)
    return request<Paginated<Document>>(`/v1/documents?${params}`)
  },

  getDocument: (id: string) => request<Document>(`/v1/documents/${encodeURIComponent(id)}`),

  uploadDocument: (file: File) => {
    const data = new FormData()
    data.append('fichier', file)
    return request<Document>('/v1/documents', { method: 'POST', body: data })
  },

  deleteDocument: (id: string) =>
    request<void>(`/v1/documents/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  listVersions: (id: string, cursor?: string) => {
    const params = new URLSearchParams({ limite: '100' })
    if (cursor) params.set('curseur', cursor)
    return request<Paginated<Version>>(`/v1/documents/${encodeURIComponent(id)}/versions?${params}`)
  },

  getVersion: (id: string, version: number) =>
    request<Version>(`/v1/documents/${encodeURIComponent(id)}/versions/${version}`),

  listSegments: (id: string, version: number, cursor?: string) => {
    const params = new URLSearchParams({ limite: '100' })
    if (cursor) params.set('curseur', cursor)
    return request<Paginated<Segment>>(
      `/v1/documents/${encodeURIComponent(id)}/versions/${version}/segments?${params}`,
    )
  },

  getVersionDiff: (id: string, version: number, contre: number) =>
    request<Diff>(
      `/v1/documents/${encodeURIComponent(id)}/versions/${version}/diff?contre=${contre}`,
    ),

  exportVersion: async (
    id: string,
    version: number,
    format: 'md' | 'txt' | 'json',
  ): Promise<{ blob: Blob; filename: string }> => {
    let response: Response
    try {
      response = await fetch(
        `${apiBase}/v1/documents/${encodeURIComponent(id)}/versions/${version}/export?format=${format}`,
      )
    } catch {
      throw new ApiError(
        0,
        'RESEAU_INDISPONIBLE',
        'Impossible de joindre le service DocAgent. Vérifiez que le backend est démarré et accessible.',
      )
    }
    if (!response.ok) {
      const payload = await lirePayload(response)
      throw new ApiError(
        response.status,
        payload.erreur?.code || `HTTP_${response.status}`,
        payload.erreur?.message || 'Impossible d’exporter cette version.',
        payload.erreur?.details,
      )
    }
    const disposition = response.headers.get('Content-Disposition') || ''
    const match = disposition.match(/filename="([^"]+)"/)
    return {
      blob: await response.blob(),
      filename: match?.[1] || `${id}_v${version}.${format}`,
    }
  },

  createAnalysis: (id: string, body: { version: number; agents?: string[] }) =>
    request<Analyse>(`/v1/documents/${encodeURIComponent(id)}/analyses`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  getAnalysis: (analyseId: string) =>
    request<Analyse>(`/v1/analyses/${encodeURIComponent(analyseId)}`),

  cancelAnalysis: (analyseId: string) =>
    request<Analyse>(`/v1/analyses/${encodeURIComponent(analyseId)}/annulation`, {
      method: 'POST',
    }),

  search: (id: string, body: { requete: string; version?: number; k?: number }) =>
    request<SearchResult>(`/v1/documents/${encodeURIComponent(id)}/recherche`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listProposals: (
    id: string,
    options?: {
      etat?: string
      agent?: string
      groupe_conflit?: string
      version?: number
      curseur?: string
    },
  ) => {
    const params = new URLSearchParams({ limite: '100' })
    if (options?.etat) params.set('etat', options.etat)
    if (options?.agent) params.set('agent', options.agent)
    if (options?.groupe_conflit) params.set('groupe_conflit', options.groupe_conflit)
    if (options?.version) params.set('version', String(options.version))
    if (options?.curseur) params.set('curseur', options.curseur)
    return request<Paginated<Proposition>>(
      `/v1/documents/${encodeURIComponent(id)}/propositions?${params}`,
    )
  },

  getProposal: (id: string) =>
    request<Proposition>(`/v1/propositions/${encodeURIComponent(id)}`),

  decideProposal: (
    id: string,
    body: { decision: 'accepter' | 'refuser' | 'remettre_en_attente'; commentaire?: string },
  ) =>
    request<Proposition>(`/v1/propositions/${encodeURIComponent(id)}/decision`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listConflictGroups: (id: string, cursor?: string) => {
    const params = new URLSearchParams({ limite: '100' })
    if (cursor) params.set('curseur', cursor)
    return request<Paginated<GroupeConflit>>(
      `/v1/documents/${encodeURIComponent(id)}/groupes-conflit?${params}`,
    )
  },

  applyProposals: async (
    id: string,
    body: { version_attendue: number; propositions: string[]; simulation: boolean },
  ) =>
    validerResultatApplication(
      await request<unknown>(`/v1/documents/${encodeURIComponent(id)}/applications`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    ),
}

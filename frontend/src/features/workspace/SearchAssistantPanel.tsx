import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import {
  ArrowUpRight,
  LoaderCircle,
  MessageSquareText,
  Search,
  Sparkles,
} from 'lucide-react'
import { Badge } from '../../design-system/Badge'
import { Button } from '../../design-system/Button'
import { EmptyState, InlineNotice } from '../../design-system/StatePanel'
import { api, ApiError, type Proof } from '../../lib/api'
import { labelModeTraitement } from '../../lib/format'

const SUGGESTED_QUERIES = ['budget', 'échéance', 'validation', 'objectif']

export function SearchAssistantPanel({
  docId,
  activeVersion,
  onJumpToSegment,
  onLaunchAnalysis,
  analysisPending,
}: {
  docId: string
  activeVersion: number
  onJumpToSegment: (segmentId: string, extract: string) => void
  onLaunchAnalysis: () => void
  analysisPending: boolean
}) {
  const [query, setQuery] = useState('')
  const [lastQuery, setLastQuery] = useState('')

  const search = useMutation({
    mutationFn: (q: string) =>
      api.search(docId, {
        requete: q,
        version: activeVersion,
      }),
    onSuccess: (_data, q) => setLastQuery(q),
  })

  const runSearch = (text: string) => {
    const trimmed = text.trim()
    if (!trimmed || search.isPending) return
    setQuery(trimmed)
    search.mutate(trimmed)
  }

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    runSearch(query)
  }

  const isIndexMissing =
    search.isError &&
    search.error instanceof ApiError &&
    search.error.code === 'INDEX_NON_DISPONIBLE'

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-[var(--border-subtle)] p-4">
        <div className="mb-2 flex items-center justify-between gap-2">
          <strong className="text-[13.5px] font-semibold text-[var(--text-primary)]">
            Interrogation documentaire (v{activeVersion})
          </strong>
          <Badge tone="ai">Sources ancrées</Badge>
        </div>
        <p className="mb-3 text-[12px] leading-relaxed text-[var(--text-secondary)]">
          Recherchez des notions, chiffres ou dates dans la version active. Cliquez sur un
          extrait pour le localiser directement dans le texte source.
        </p>

        <form onSubmit={handleSubmit} className="flex gap-2">
          <label htmlFor="workspace-search-input" className="sr-only">
            Rechercher un passage dans le document
          </label>
          <input
            id="workspace-search-input"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Ex. budget, date, gouvernance…"
            className="h-9.5 min-w-0 flex-1 rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] px-3 text-[13px] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
          />
          <Button type="submit" disabled={!query.trim() || search.isPending}>
            {search.isPending ? (
              <LoaderCircle size={15} className="animate-spin" />
            ) : (
              <Search size={15} />
            )}
            Chercher
          </Button>
        </form>

        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-[var(--text-muted)]">Exemples :</span>
          {SUGGESTED_QUERIES.map((term) => (
            <button
              key={term}
              type="button"
              onClick={() => runSearch(term)}
              className="rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)] px-2 py-0.5 text-[11.5px] text-[var(--text-secondary)] hover:border-[var(--accent-primary)] hover:text-[var(--accent-primary)]"
            >
              {term}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {isIndexMissing ? (
          <EmptyState
            compact
            icon={Sparkles}
            title="Version non encore indexée"
            description="L’index de recherche est construit automatiquement lors de l’analyse de cette version (DEC-117). Lancez une analyse pour activer la recherche."
            action={
              <Button onClick={onLaunchAnalysis} disabled={analysisPending}>
                {analysisPending ? (
                  <>
                    <LoaderCircle size={15} className="animate-spin" />
                    Analyse en cours…
                  </>
                ) : (
                  <>
                    <Sparkles size={15} />
                    Analyser la version {activeVersion}
                  </>
                )}
              </Button>
            }
          />
        ) : search.isError ? (
          <div
            role="alert"
            className="rounded-lg border border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] px-3.5 py-3 text-[12.5px] text-[var(--status-rejected)]"
          >
            {search.error instanceof ApiError
              ? search.error.message
              : 'La recherche est momentanément indisponible.'}
          </div>
        ) : search.data ? (
          <>
            <div className="flex items-center justify-between text-[12px] text-[var(--text-secondary)]">
              <span>
                {search.data.elements.length} passage
                {search.data.elements.length > 1 ? 's' : ''} pour « {lastQuery} »
              </span>
              <Badge tone="neutral">{labelModeTraitement(search.data.mode_traitement)}</Badge>
            </div>

            {search.data.elements.length === 0 ? (
              <EmptyState
                compact
                icon={Search}
                title="Aucun passage correspondant"
                description="Essayez un autre mot-clé présent dans le document."
              />
            ) : (
              <div className="space-y-2.5">
                {search.data.elements.map((item) => (
                  <SearchResultCard
                    key={`${item.segment_id}-${item.rang_lexical ?? 'n'}`}
                    proof={item}
                    onSelect={() => onJumpToSegment(item.segment_id, item.extrait)}
                  />
                ))}
              </div>
            )}
          </>
        ) : (
          <EmptyState
            compact
            icon={MessageSquareText}
            title="Interrogez le texte source"
            description="Saisissez un terme ou cliquez un exemple ci-dessus pour retrouver les segments pertinents classés par score de recherche."
          />
        )}

        <InlineNotice tone="info" title="Dialogue conversationnel IA">
          La recherche ci-dessus utilise l’endpoint réel d’inspection du noyau. La synthèse
          conversationnelle multi-tours sera branchée dès la mise à disposition du contrat
          d’API conversationnel par le backend.
        </InlineNotice>
      </div>
    </div>
  )
}

function SearchResultCard({
  proof,
  onSelect,
}: {
  proof: Proof
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className="group block w-full rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3.5 text-start transition-colors hover:border-[var(--accent-ai)] hover:bg-[var(--accent-ai-soft)]/30"
    >
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <span className="font-code text-[11px] font-semibold text-[var(--accent-ai)]">
          {proof.segment_id}
        </span>
        <span className="inline-flex items-center gap-1 font-code text-[11px] text-[var(--text-muted)]">
          {proof.rang_lexical != null && `#${proof.rang_lexical}`}
          {proof.score_fusion > 0 && ` · score ${proof.score_fusion.toFixed(3)}`}
          <ArrowUpRight
            size={13}
            className="text-[var(--text-muted)] group-hover:text-[var(--accent-ai)]"
          />
        </span>
      </div>
      <p className="m-0 text-[12.5px] leading-relaxed text-[var(--text-primary)]">
        « {proof.extrait} »
      </p>
    </button>
  )
}

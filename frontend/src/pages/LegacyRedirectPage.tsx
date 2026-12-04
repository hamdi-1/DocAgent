import { useQuery } from '@tanstack/react-query'
import { ArrowRight, FileText, GitCompareArrows, Sparkles } from 'lucide-react'
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { Badge } from '../design-system/Badge'
import { Button } from '../design-system/Button'
import { DocumentListSkeleton } from '../design-system/Skeleton'
import { EmptyState, ErrorState } from '../design-system/StatePanel'
import { api } from '../lib/api'
import { formatDate } from '../lib/format'

export function LegacyRedirectPage({
  targetTab,
}: {
  targetTab: 'constats' | 'propositions'
}) {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const docId = searchParams.get('documentId') || searchParams.get('doc') || ''

  const docs = useQuery({
    queryKey: ['documents'],
    queryFn: () => api.listDocuments(),
    enabled: !docId,
  })

  if (docId) {
    return (
      <Navigate
        to={`/documents/${encodeURIComponent(docId)}?onglet=${targetTab}`}
        replace
      />
    )
  }

  const isAnalysis = targetTab === 'constats'
  const Icon = isAnalysis ? Sparkles : GitCompareArrows

  return (
    <div className="space-y-6">
      <header>
        <div className="font-code text-[11.5px] font-semibold tracking-[0.08em] text-[var(--accent-ai)] uppercase">
          {isAnalysis ? 'Inspection & Recherche' : 'Validation humaine'}
        </div>
        <h1 className="mt-1 text-[26px] font-bold tracking-[-0.025em]">
          {isAnalysis ? 'Analyses documentaires' : 'Revue des propositions'}
        </h1>
        <p className="mt-1 max-w-[640px] text-[13.5px] text-[var(--text-secondary)]">
          {isAnalysis
            ? 'Sélectionnez un document pour ouvrir l’atelier unifié, lancer une analyse et inspecter les preuves directement face au texte.'
            : 'Sélectionnez un document pour examiner ses propositions, comparer le diff et appliquer vos décisions face au texte source.'}
        </p>
      </header>

      {docs.isPending ? (
        <DocumentListSkeleton />
      ) : docs.isError ? (
        <ErrorState error={docs.error} retry={() => void docs.refetch()} />
      ) : docs.data.elements.length === 0 ? (
        <EmptyState
          icon={Icon}
          title="Aucun document disponible"
          description="Importez d’abord un document depuis la bibliothèque pour lancer une analyse et examiner des propositions."
          action={<Button onClick={() => navigate('/')}>Aller à la bibliothèque</Button>}
        />
      ) : (
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
          {docs.data.elements.map((doc) => (
            <button
              key={doc.doc_id}
              type="button"
              onClick={() =>
                navigate(`/documents/${encodeURIComponent(doc.doc_id)}?onglet=${targetTab}`)
              }
              className="flex flex-col justify-between rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-5 text-start shadow-[var(--shadow-xs)] transition-all hover:border-[var(--accent-primary)] hover:shadow-[var(--shadow-sm)]"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="grid h-9 w-9 place-items-center rounded-lg bg-[var(--accent-primary-soft)] text-[var(--accent-primary)]">
                    <FileText size={17} />
                  </span>
                  <Badge tone="primary">v{doc.version_courante}</Badge>
                </div>
                <strong className="mt-4 block text-[15px] font-semibold text-[var(--text-primary)]">
                  {doc.titre || 'Document sans titre'}
                </strong>
                <span className="mt-1 block text-[12px] text-[var(--text-muted)]">
                  {doc.format_origine.toUpperCase()} · {formatDate(doc.cree_le)}
                </span>
              </div>
              <span className="mt-4 inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--accent-primary)]">
                {isAnalysis ? 'Ouvrir les analyses' : 'Ouvrir les propositions'}
                <ArrowRight size={14} />
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

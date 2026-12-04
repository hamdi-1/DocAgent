import { useMemo, useState } from 'react'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Download,
  GitCompareArrows,
  History,
  ListTree,
  LoaderCircle,
  Search,
  Sparkles,
} from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useToast } from '../contexts/toast'
import { Badge } from '../design-system/Badge'
import { Button } from '../design-system/Button'
import { EmptyState, ErrorState, InlineNotice, LoadingState } from '../design-system/StatePanel'
import { AnalysisPanel } from '../features/workspace/AnalysisPanel'
import { ProposalsPanel } from '../features/workspace/ProposalsPanel'
import { SearchAssistantPanel } from '../features/workspace/SearchAssistantPanel'
import { SegmentedReader } from '../features/workspace/SegmentedReader'
import { VersionDiffDialog } from '../features/workspace/VersionDiffDialog'
import { api, ApiError, type Analyse, type Proposition } from '../lib/api'
import { cn } from '../lib/cn'
import { formatDate } from '../lib/format'

type InspectorTab = 'propositions' | 'constats' | 'recherche'
type MobileView = 'document' | InspectorTab

function parseTab(raw: string | null): InspectorTab {
  if (raw === 'constats' || raw === 'recherche' || raw === 'propositions') return raw
  return 'propositions'
}

function outlineIndentClass(niveau: number): string {
  const depth = Math.max(0, Math.min(4, niveau - 1))
  return ['ps-0', 'ps-3', 'ps-6', 'ps-9', 'ps-12'][depth] ?? 'ps-0'
}

export function DocumentWorkspacePage() {
  const { docId = '' } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const activeTab = parseTab(searchParams.get('onglet'))
  const requestedVersionParam = Number(searchParams.get('version'))

  const [mobileView, setMobileView] = useState<MobileView>('document')
  const [outlineOpen, setOutlineOpen] = useState(false)
  const [readerMode, setReaderMode] = useState<'segmented' | 'raw'>('segmented')
  const [activeSegmentId, setActiveSegmentId] = useState<string | null>(null)
  const [activeExtract, setActiveExtract] = useState<string | null>(null)
  const [analysis, setAnalysis] = useState<Analyse | null>(null)
  const [diffDialogOpen, setDiffDialogOpen] = useState(false)
  const [exportingFormat, setExportingFormat] = useState<'md' | 'txt' | 'json' | null>(null)

  const docQuery = useQuery({
    queryKey: ['document', docId],
    queryFn: () => api.getDocument(docId),
    enabled: Boolean(docId),
    retry: false,
  })

  const activeVersion =
    Number.isInteger(requestedVersionParam) && requestedVersionParam >= 1
      ? requestedVersionParam
      : (docQuery.data?.version_courante ?? 1)

  const isViewingLatest =
    !docQuery.data || activeVersion === docQuery.data.version_courante

  const versionsQuery = useQuery({
    queryKey: ['versions', docId],
    queryFn: () => api.listVersions(docId),
    enabled: Boolean(docId) && docQuery.isSuccess,
  })

  const versionQuery = useQuery({
    queryKey: ['version', docId, activeVersion],
    queryFn: () => api.getVersion(docId, activeVersion),
    enabled: Boolean(docId) && docQuery.isSuccess,
  })

  const segmentsQuery = useQuery({
    queryKey: ['segments', docId, activeVersion],
    queryFn: () => api.listSegments(docId, activeVersion),
    enabled: Boolean(docId) && docQuery.isSuccess,
  })

  const proposalsQuery = useInfiniteQuery({
    queryKey: ['proposals', docId],
    queryFn: ({ pageParam }) => api.listProposals(docId, { curseur: pageParam }),
    enabled: Boolean(docId) && docQuery.isSuccess,
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.suivant ?? undefined,
  })

  const conflictsQuery = useQuery({
    queryKey: ['conflicts', docId],
    queryFn: () => api.listConflictGroups(docId),
    enabled: Boolean(docId) && docQuery.isSuccess,
  })

  const runAnalysis = useMutation({
    mutationFn: () => api.createAnalysis(docId, { version: activeVersion }),
    onSuccess: async (result) => {
      setAnalysis(result)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['proposals', docId] }),
        queryClient.invalidateQueries({ queryKey: ['conflicts', docId] }),
      ])
      notify({
        tone: 'success',
        title: `Analyse terminée (v${result.version})`,
        description: `${result.constats.length} constat(s) et ${result.propositions_emises} proposition(s) émise(s).`,
      })
      setTab('constats')
    },
    onError: (err) => {
      notify({
        tone: 'error',
        title: 'Analyse impossible',
        description: err instanceof ApiError ? err.message : 'Erreur inattendue.',
      })
    },
  })

  const setTab = (next: InspectorTab) => {
    setSearchParams(
      (current) => {
        const params = new URLSearchParams(current)
        params.set('onglet', next)
        return params
      },
      { replace: true },
    )
    setMobileView(next)
  }

  const selectVersion = (ver: number) => {
    setActiveSegmentId(null)
    setActiveExtract(null)
    setSearchParams(
      (current) => {
        const params = new URLSearchParams(current)
        if (docQuery.data && ver === docQuery.data.version_courante) {
          params.delete('version')
        } else {
          params.set('version', String(ver))
        }
        return params
      },
      { replace: true },
    )
  }

  const allProposals = useMemo(
    () => proposalsQuery.data?.pages.flatMap((page) => page.elements) ?? [],
    [proposalsQuery.data],
  )

  const proposalsBySegment = useMemo(() => {
    const map = new Map<string, Proposition[]>()
    for (const prop of allProposals) {
      if (prop.version_base !== activeVersion) continue
      const segId = prop.segment_id || prop.preuves[0]?.segment_id
      if (!segId) continue
      const list = map.get(segId) ?? []
      list.push(prop)
      map.set(segId, list)
    }
    return map
  }, [allProposals, activeVersion])

  const pendingProposalsCount = allProposals.filter(
    (p) => p.etat === 'en_attente' || p.etat === 'acceptee',
  ).length

  const handleJumpToSegment = (segmentId: string, extract: string | null) => {
    setReaderMode('segmented')
    setActiveSegmentId(segmentId)
    setActiveExtract(extract)
    setMobileView('document')
  }

  const handleExport = async (format: 'md' | 'txt' | 'json') => {
    if (!docId) return
    setExportingFormat(format)
    try {
      const { blob, filename } = await api.exportVersion(docId, activeVersion, format)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Export impossible',
        description: err instanceof ApiError ? err.message : 'Erreur inattendue.',
      })
    } finally {
      setExportingFormat(null)
    }
  }

  if (docQuery.isPending) {
    return (
      <div className="mx-auto w-full max-w-[1100px] p-6">
        <LoadingState label="Ouverture de l’atelier documentaire…" />
      </div>
    )
  }

  if (docQuery.isError || !docQuery.data) {
    const isNotFound = docQuery.error instanceof ApiError && docQuery.error.status === 404
    return (
      <div className="mx-auto w-full max-w-[780px] p-6">
        {isNotFound ? (
          <EmptyState
            title="Document introuvable"
            description="Ce document n’existe plus dans la session active ou son identifiant est invalide."
            action={
              <Link to="/" className="inline-flex">
                <Button>
                  <ArrowLeft size={15} />
                  Retour à la bibliothèque
                </Button>
              </Link>
            }
          />
        ) : (
          <ErrorState error={docQuery.error} retry={() => void docQuery.refetch()} />
        )}
      </div>
    )
  }

  const activeAnalysis =
    analysis && analysis.doc_id === docId && analysis.version === activeVersion
      ? analysis
      : null

  const doc = docQuery.data
  const versions = versionsQuery.data?.elements ?? []
  const segments = segmentsQuery.data?.elements ?? []
  const hierarchie = versionQuery.data?.hierarchie ?? []

  return (
    <div className="flex min-h-[calc(100vh-54px)] flex-col bg-[var(--bg-canvas)]">
      {/* Barre de commande du document */}
      <div className="border-b border-[var(--border-default)] bg-[var(--bg-surface)] px-4 py-3 md:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <Link
              to="/"
              aria-label="Retour à la bibliothèque"
              className="grid h-8.5 w-8.5 shrink-0 place-items-center rounded-lg border border-[var(--border-default)] text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            >
              <ArrowLeft size={16} />
            </Link>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="truncate text-[17px] font-bold tracking-[-0.02em] text-[var(--text-primary)]">
                  {doc.titre || 'Document sans titre'}
                </h1>
                <Badge tone="neutral">{doc.format_origine.toUpperCase()}</Badge>
                {doc.langue && <Badge tone="neutral">{doc.langue.toUpperCase()}</Badge>}
              </div>
              <p className="text-[12px] text-[var(--text-muted)]">
                Importé le {formatDate(doc.cree_le)} · Version courante v{doc.version_courante}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setOutlineOpen((v) => !v)}
              aria-expanded={outlineOpen}
            >
              <ListTree size={14} />
              Sommaire
            </Button>

            {/* Sélecteur de version */}
            <div className="flex items-center gap-1.5">
              <label htmlFor="workspace-version-select" className="sr-only">
                Version consultée
              </label>
              <select
                id="workspace-version-select"
                value={activeVersion}
                onChange={(event) => selectVersion(Number(event.target.value))}
                className="h-8 rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2.5 font-code text-[12px] font-medium text-[var(--text-primary)]"
              >
                {(versions.length > 0
                  ? versions
                  : [{ version: doc.version_courante }]
                ).map((v) => (
                  <option key={v.version} value={v.version}>
                    v{v.version}
                    {v.version === doc.version_courante ? ' (courante)' : ' (archive)'}
                  </option>
                ))}
              </select>
            </div>

            {versions.length >= 2 && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setDiffDialogOpen(true)}
              >
                <History size={14} />
                Comparer
              </Button>
            )}

            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleExport(doc.format_origine)}
              disabled={exportingFormat !== null}
            >
              <Download size={14} />
              Exporter .{doc.format_origine}
            </Button>

            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleExport('json')}
              disabled={exportingFormat !== null}
            >
              <Download size={14} />
              Rapport JSON
            </Button>

            <Button
              size="sm"
              onClick={() => runAnalysis.mutate()}
              disabled={runAnalysis.isPending}
            >
              {runAnalysis.isPending ? (
                <>
                  <LoaderCircle size={14} className="animate-spin" />
                  Analyse…
                </>
              ) : (
                <>
                  <Sparkles size={14} />
                  Analyser v{activeVersion}
                </>
              )}
            </Button>
          </div>
        </div>

        {/* Avertissements d'import ou consultation d'une version antérieure */}
        {(!isViewingLatest || doc.avertissements.length > 0) && (
          <div className="mt-3 space-y-2">
            {!isViewingLatest && (
              <InlineNotice tone="warning" title={`Consultation de la version archivée v${activeVersion}`}>
                Cette version est immuable et affichée en lecture seule.{' '}
                <button
                  type="button"
                  onClick={() => selectVersion(doc.version_courante)}
                  className="font-semibold underline"
                >
                  Revenir à la version courante (v{doc.version_courante})
                </button>
              </InlineNotice>
            )}
            {doc.avertissements.length > 0 && (
              <div className="flex items-start gap-2 rounded-lg border border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] px-3 py-2 text-[12px] text-[var(--status-pending)]">
                <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                <span>Avertissements d’import : {doc.avertissements.join(' · ')}</span>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Sélecteur de vue mobile (< 1024px) */}
      <div
        role="tablist"
        aria-label="Vues de l’atelier mobile"
        className="grid grid-cols-4 border-b border-[var(--border-default)] bg-[var(--bg-surface)] lg:hidden"
      >
        {(
          [
            { id: 'document', label: 'Texte', icon: BookOpen },
            { id: 'propositions', label: `Revue (${pendingProposalsCount})`, icon: GitCompareArrows },
            { id: 'constats', label: 'Constats', icon: Sparkles },
            { id: 'recherche', label: 'Chercher', icon: Search },
          ] as { id: MobileView; label: string; icon: typeof BookOpen }[]
        ).map(({ id, label, icon: Icon }) => {
          const active = mobileView === id
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => {
                setMobileView(id)
                if (id !== 'document') setTab(id)
              }}
              className={cn(
                'flex flex-col items-center justify-center gap-1 border-b-2 py-2.5 text-[11.5px] font-semibold transition-colors',
                active
                  ? 'border-[var(--accent-primary)] text-[var(--accent-primary)]'
                  : 'border-transparent text-[var(--text-muted)]',
              )}
            >
              <Icon size={15} />
              <span className="truncate">{label}</span>
            </button>
          )
        })}
      </div>

      {/* Corps principal : Sommaire (optionnel) + Lecteur central + Panneau Intelligence */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Rail sommaire escamotable */}
        {outlineOpen && (
          <aside
            aria-label="Sommaire du document"
            className="w-[240px] shrink-0 overflow-y-auto border-e border-[var(--border-default)] bg-[var(--bg-surface)] p-4"
          >
            <strong className="mb-3 block font-code text-[11px] font-semibold tracking-[0.06em] text-[var(--text-muted)] uppercase">
              Structure (v{activeVersion})
            </strong>
            {hierarchie.length === 0 ? (
              <p className="text-[12.5px] text-[var(--text-muted)]">
                Aucune hiérarchie de titres détectée dans cette version.
              </p>
            ) : (
              <ul className="m-0 list-none space-y-1 p-0">
                {hierarchie.map((section, idx) => (
                  <li
                    key={`${section.chemin_section.join('/')}-${section.niveau}-${idx}`}
                    className={cn(
                      'rounded-md py-1 text-[12.5px] text-[var(--text-secondary)]',
                      outlineIndentClass(section.niveau),
                    )}
                  >
                    <span className="font-medium text-[var(--text-primary)]">
                      {section.titre}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </aside>
        )}

        {/* Canevas de lecture central (vérité documentaire) */}
        <section
          aria-label="Lecteur du document"
          className={cn(
            'min-w-0 flex-1 bg-[var(--bg-surface)]',
            mobileView === 'document' ? 'flex flex-col' : 'hidden lg:flex lg:flex-col',
          )}
        >
          <SegmentedReader
            version={versionQuery.data}
            segments={segments}
            isLoading={versionQuery.isPending || segmentsQuery.isPending}
            error={versionQuery.error || segmentsQuery.error}
            activeSegmentId={activeSegmentId}
            activeExtract={activeExtract}
            proposalsBySegment={proposalsBySegment}
            viewMode={readerMode}
            onViewModeChange={setReaderMode}
            onSelectSegment={(segId) => {
              setActiveSegmentId(segId)
              setActiveExtract(null)
            }}
            onRetry={() => {
              void versionQuery.refetch()
              void segmentsQuery.refetch()
            }}
          />
        </section>

        {/* Panneau Intelligence à droite */}
        <aside
          aria-label="Panneau d’intelligence et de revue"
          className={cn(
            'w-full flex-col border-s border-[var(--border-default)] bg-[var(--bg-canvas)] lg:w-[420px] lg:shrink-0 xl:w-[460px]',
            mobileView !== 'document' ? 'flex' : 'hidden lg:flex',
          )}
        >
          {/* Onglets desktop du panneau droit */}
          <div
            role="tablist"
            aria-label="Outils d’analyse et de revue"
            className="hidden grid-cols-3 border-b border-[var(--border-default)] bg-[var(--bg-surface)] lg:grid"
          >
            {(
              [
                {
                  id: 'propositions',
                  label: 'Propositions',
                  count: allProposals.length,
                  icon: GitCompareArrows,
                },
                {
                  id: 'constats',
                  label: 'Constats',
                  count: activeAnalysis?.constats.length ?? 0,
                  icon: Sparkles,
                },
                {
                  id: 'recherche',
                  label: 'Recherche',
                  count: null,
                  icon: Search,
                },
              ] as {
                id: InspectorTab
                label: string
                count: number | null
                icon: typeof Sparkles
              }[]
            ).map(({ id, label, count, icon: Icon }) => {
              const active = activeTab === id
              return (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setTab(id)}
                  className={cn(
                    'flex items-center justify-center gap-1.5 border-b-2 px-2 py-3 text-[12.5px] font-semibold transition-colors',
                    active
                      ? 'border-[var(--accent-primary)] text-[var(--accent-primary)]'
                      : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]',
                  )}
                >
                  <Icon size={14} />
                  <span>{label}</span>
                  {count !== null && count > 0 && (
                    <span className="rounded-full bg-[var(--bg-subtle)] px-1.5 py-0.2 font-code text-[10.5px]">
                      {count}
                    </span>
                  )}
                </button>
              )
            })}
          </div>

          <div className="min-h-0 flex-1 overflow-hidden">
            {activeTab === 'propositions' && (
              <ProposalsPanel
                doc={doc}
                proposals={allProposals}
                conflictGroups={conflictsQuery.data?.elements ?? []}
                isPending={proposalsQuery.isPending}
                isError={proposalsQuery.isError}
                error={proposalsQuery.error}
                hasNextPage={Boolean(proposalsQuery.hasNextPage)}
                isFetchingNextPage={proposalsQuery.isFetchingNextPage}
                onFetchNextPage={() => void proposalsQuery.fetchNextPage()}
                onRetry={() => void proposalsQuery.refetch()}
                onJumpToSegment={handleJumpToSegment}
                onLaunchAnalysis={() => runAnalysis.mutate()}
                analysisPending={runAnalysis.isPending}
                onVersionCreated={(nextVersion) => selectVersion(nextVersion)}
              />
            )}

            {activeTab === 'constats' && (
              <AnalysisPanel
                activeVersion={activeVersion}
                analysis={activeAnalysis}
                isRunning={runAnalysis.isPending}
                error={runAnalysis.error}
                onRun={() => runAnalysis.mutate()}
                onJumpToSegment={(segId, extract) => handleJumpToSegment(segId, extract)}
                onOpenProposals={() => setTab('propositions')}
              />
            )}

            {activeTab === 'recherche' && (
              <SearchAssistantPanel
                docId={doc.doc_id}
                activeVersion={activeVersion}
                onJumpToSegment={(segId, extract) => handleJumpToSegment(segId, extract)}
                onLaunchAnalysis={() => runAnalysis.mutate()}
                analysisPending={runAnalysis.isPending}
              />
            )}
          </div>
        </aside>
      </div>

      {diffDialogOpen && versions.length >= 2 && (
        <VersionDiffDialog
          open={diffDialogOpen}
          onOpenChange={setDiffDialogOpen}
          docId={doc.doc_id}
          versions={versions}
          defaultFrom={versions[Math.max(0, versions.length - 2)].version}
          defaultTo={versions[versions.length - 1].version}
        />
      )}
    </div>
  )
}

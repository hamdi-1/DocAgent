import { useEffect, useRef, type ReactNode } from 'react'
import { AlignLeft, FileCode2, Hash, Layers } from 'lucide-react'
import { useTheme } from '../../contexts/theme'
import { Badge } from '../../design-system/Badge'
import { ReaderSkeleton } from '../../design-system/Skeleton'
import { ErrorState } from '../../design-system/StatePanel'
import type { Proposition, Segment, Version } from '../../lib/api'
import { cn } from '../../lib/cn'

function renderTextWithExtract(text: string, extract: string | null): ReactNode {
  if (!extract) return text
  const index = text.indexOf(extract)
  if (index === -1) return text
  const before = text.slice(0, index)
  const match = text.slice(index, index + extract.length)
  const after = text.slice(index + extract.length)
  return (
    <>
      {before}
      <mark className="rounded bg-[var(--accent-ai-soft)] px-0.5 text-[var(--text-primary)] ring-1 ring-[var(--accent-ai-border)]">
        {match}
      </mark>
      {after}
    </>
  )
}

export function SegmentedReader({
  version,
  segments,
  isLoading,
  error,
  activeSegmentId,
  activeExtract,
  proposalsBySegment,
  viewMode,
  onViewModeChange,
  onSelectSegment,
  onRetry,
}: {
  version: Version | undefined
  segments: Segment[]
  isLoading: boolean
  error: unknown
  activeSegmentId: string | null
  activeExtract: string | null
  proposalsBySegment: Map<string, Proposition[]>
  viewMode: 'segmented' | 'raw'
  onViewModeChange: (mode: 'segmented' | 'raw') => void
  onSelectSegment: (segmentId: string) => void
  onRetry: () => void
}) {
  const { readerFont } = useTheme()
  const segmentRefs = useRef<Map<string, HTMLElement>>(new Map())

  useEffect(() => {
    if (!activeSegmentId || viewMode !== 'segmented') return
    const node = segmentRefs.current.get(activeSegmentId)
    if (node) {
      node.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [activeSegmentId, viewMode])

  if (isLoading) {
    return (
      <div className="px-5 py-6 sm:px-8">
        <ReaderSkeleton />
      </div>
    )
  }

  if (error) {
    return (
      <div className="p-5 sm:p-8">
        <ErrorState error={error} retry={onRetry} />
      </div>
    )
  }

  const fontClass = readerFont === 'editorial' ? 'font-editorial' : 'font-ui'

  return (
    <div className="flex h-full flex-col">
      {/* Barre locale du lecteur */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 sm:px-6">
        <div className="flex items-center gap-2 text-[12px] text-[var(--text-muted)]">
          <span className="inline-flex items-center gap-1 font-medium text-[var(--text-secondary)]">
            <Layers size={13} />
            {segments.length} segment{segments.length > 1 ? 's' : ''}
          </span>
          {version?.hash && (
            <span className="hidden items-center gap-1 font-code text-[11px] sm:inline-flex">
              <Hash size={11} />
              {version.hash.slice(0, 12)}
            </span>
          )}
        </div>

        <div
          role="tablist"
          aria-label="Mode d’affichage du document"
          className="inline-flex rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] p-0.5"
        >
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === 'segmented'}
            onClick={() => onViewModeChange('segmented')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium transition-colors',
              viewMode === 'segmented'
                ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]',
            )}
          >
            <AlignLeft size={13} />
            Lecture ancrée
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === 'raw'}
            onClick={() => onViewModeChange('raw')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium transition-colors',
              viewMode === 'raw'
                ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]',
            )}
          >
            <FileCode2 size={13} />
            Texte source brut
          </button>
        </div>
      </div>

      {/* Feuille de lecture */}
      <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8 md:py-8">
        <div className="mx-auto max-w-[68ch]">
          {viewMode === 'raw' || segments.length === 0 ? (
            <pre
              className={cn(
                'm-0 whitespace-pre-wrap text-[15.5px] leading-[1.85] text-[var(--text-primary)]',
                fontClass,
              )}
            >
              {version?.contenu || 'Aucun contenu disponible pour cette version.'}
            </pre>
          ) : (
            <div className="space-y-4">
              {segments.map((segment, index) => {
                const prevPath = index > 0 ? segments[index - 1].chemin_section.join(' / ') : ''
                const currentPath = segment.chemin_section.join(' / ')
                const showSectionHeader = Boolean(currentPath) && currentPath !== prevPath
                const isActive = activeSegmentId === segment.segment_id
                const linkedProps = proposalsBySegment.get(segment.segment_id) ?? []
                const pendingCount = linkedProps.filter((p) => p.etat === 'en_attente').length
                const acceptedCount = linkedProps.filter((p) => p.etat === 'acceptee').length

                return (
                  <div key={segment.segment_id}>
                    {showSectionHeader && (
                      <div className="mb-2 mt-6 border-b border-[var(--border-subtle)] pb-1.5 first:mt-0">
                        <span className="font-code text-[11px] font-medium tracking-[0.04em] text-[var(--accent-primary)] uppercase">
                          {segment.chemin_section.join(' › ')}
                        </span>
                      </div>
                    )}

                    <article
                      ref={(el) => {
                        if (el) segmentRefs.current.set(segment.segment_id, el)
                        else segmentRefs.current.delete(segment.segment_id)
                      }}
                      onClick={() => onSelectSegment(segment.segment_id)}
                      className={cn(
                        'group relative rounded-lg border border-transparent px-3.5 py-2.5 transition-colors duration-[150ms]',
                        isActive
                          ? 'segment-highlighted border-[var(--accent-ai-border)]'
                          : 'hover:border-[var(--border-subtle)] hover:bg-[var(--bg-canvas)]/60',
                        pendingCount > 0 &&
                          !isActive &&
                          'border-s-[3px] border-s-[var(--status-pending)]',
                        acceptedCount > 0 &&
                          pendingCount === 0 &&
                          !isActive &&
                          'border-s-[3px] border-s-[var(--status-accepted)]',
                      )}
                    >
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                        <span className="font-code text-[11px] text-[var(--text-muted)]">
                          §{index + 1} · {segment.segment_id}
                        </span>
                        <div className="flex items-center gap-1.5">
                          {pendingCount > 0 && (
                            <Badge tone="pending">
                              {pendingCount} à examiner
                            </Badge>
                          )}
                          {acceptedCount > 0 && (
                            <Badge tone="accepted">
                              {acceptedCount} acceptée{acceptedCount > 1 ? 's' : ''}
                            </Badge>
                          )}
                        </div>
                      </div>

                      <p
                        className={cn(
                          'm-0 whitespace-pre-wrap text-[16px] leading-[1.78] text-[var(--text-primary)]',
                          fontClass,
                        )}
                      >
                        {renderTextWithExtract(
                          segment.texte,
                          isActive ? activeExtract : null,
                        )}
                      </p>
                    </article>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

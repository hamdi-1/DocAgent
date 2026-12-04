import { useState } from 'react'
import { Columns2, Rows3 } from 'lucide-react'
import type { BlocDiff } from '../../lib/api'
import { cn } from '../../lib/cn'

export function DiffView({
  blocs,
  compact = false,
}: {
  blocs: BlocDiff[]
  compact?: boolean
}) {
  const [mode, setMode] = useState<'unified' | 'split'>('unified')
  const [showUnchanged, setShowUnchanged] = useState(false)

  const changedCount = blocs.filter((b) => b.type !== 'egal').length
  const visibleBlocs = showUnchanged ? blocs : blocs.filter((b) => b.type !== 'egal')

  if (blocs.length === 0) {
    return (
      <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-3 text-[12.5px] text-[var(--text-secondary)]">
        Aucun bloc de différence à afficher.
      </p>
    )
  }

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
        <span className="text-[var(--text-secondary)]">
          {changedCount} bloc{changedCount > 1 ? 's' : ''} modifié{changedCount > 1 ? 's' : ''} sur{' '}
          {blocs.length}
        </span>
        <div className="flex items-center gap-2">
          {blocs.length > changedCount && (
            <button
              type="button"
              onClick={() => setShowUnchanged((v) => !v)}
              className="rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            >
              {showUnchanged ? 'Masquer inchangés' : 'Voir le contexte'}
            </button>
          )}
          {!compact && (
            <div
              role="group"
              aria-label="Mode d’affichage du diff"
              className="inline-flex rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] p-0.5"
            >
              <button
                type="button"
                onClick={() => setMode('unified')}
                aria-pressed={mode === 'unified'}
                className={cn(
                  'inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-medium',
                  mode === 'unified'
                    ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]'
                    : 'text-[var(--text-muted)]',
                )}
              >
                <Rows3 size={13} />
                Unifié
              </button>
              <button
                type="button"
                onClick={() => setMode('split')}
                aria-pressed={mode === 'split'}
                className={cn(
                  'inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-medium',
                  mode === 'split'
                    ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]'
                    : 'text-[var(--text-muted)]',
                )}
              >
                <Columns2 size={13} />
                Côte à côte
              </button>
            </div>
          )}
        </div>
      </div>

      {visibleBlocs.length === 0 ? (
        <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-3 text-[12.5px] text-[var(--text-secondary)]">
          Aucune différence textuelle entre ces deux versions.
        </p>
      ) : (
        <div className="space-y-2">
          {visibleBlocs.map((block, index) => (
            <DiffBlockItem
              key={`${block.type}-${block.segment_id ?? 'none'}-${index}`}
              block={block}
              split={!compact && mode === 'split'}
            />
          ))}
        </div>
      )}
    </div>
  )
}

function DiffBlockItem({ block, split }: { block: BlocDiff; split: boolean }) {
  const meta = {
    ajout: {
      label: 'Ajout',
      border: 'border-s-[3px] border-s-[var(--status-accepted)]',
      labelColor: 'text-[var(--status-accepted)]',
    },
    suppression: {
      label: 'Suppression',
      border: 'border-s-[3px] border-s-[var(--status-rejected)]',
      labelColor: 'text-[var(--status-rejected)]',
    },
    remplacement: {
      label: 'Remplacement',
      border: 'border-s-[3px] border-s-[var(--accent-ai)]',
      labelColor: 'text-[var(--accent-ai)]',
    },
    egal: {
      label: 'Inchangé',
      border: 'border-s-[3px] border-s-[var(--border-default)]',
      labelColor: 'text-[var(--text-muted)]',
    },
  }[block.type]

  return (
    <div
      className={cn(
        'overflow-hidden rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-[12.5px]',
        meta.border,
      )}
    >
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5">
        <span className={cn('font-code text-[11px] font-semibold uppercase', meta.labelColor)}>
          {meta.label}
        </span>
        {block.segment_id && (
          <span className="font-code text-[11px] text-[var(--text-muted)]">
            {block.segment_id}
          </span>
        )}
      </div>

      {block.type === 'egal' ? (
        <pre className="m-0 whitespace-pre-wrap px-3 py-2.5 font-sans text-[12.5px] leading-relaxed text-[var(--text-secondary)]">
          {block.avant || block.apres}
        </pre>
      ) : split && block.type === 'remplacement' ? (
        <div className="grid grid-cols-1 divide-y divide-[var(--border-subtle)] sm:grid-cols-2 sm:divide-x sm:divide-y-0">
          <div className="bg-[var(--status-rejected-bg)] px-3 py-2.5">
            <span className="sr-only">Texte supprimé : </span>
            <del className="whitespace-pre-wrap text-[var(--status-rejected)] no-underline line-through decoration-[var(--status-rejected)]/60">
              {block.avant}
            </del>
          </div>
          <div className="bg-[var(--status-accepted-bg)] px-3 py-2.5">
            <span className="sr-only">Texte ajouté : </span>
            <ins className="whitespace-pre-wrap text-[var(--status-accepted)] no-underline">
              {block.apres}
            </ins>
          </div>
        </div>
      ) : (
        <div className="divide-y divide-[var(--border-subtle)]">
          {block.avant && (
            <div className="bg-[var(--status-rejected-bg)] px-3 py-2">
              <span className="sr-only">Texte supprimé : </span>
              <span className="me-1.5 font-code font-bold text-[var(--status-rejected)]">−</span>
              <del className="whitespace-pre-wrap text-[var(--status-rejected)]">
                {block.avant}
              </del>
            </div>
          )}
          {block.apres && (
            <div className="bg-[var(--status-accepted-bg)] px-3 py-2">
              <span className="sr-only">Texte ajouté : </span>
              <span className="me-1.5 font-code font-bold text-[var(--status-accepted)]">+</span>
              <ins className="whitespace-pre-wrap text-[var(--status-accepted)] no-underline">
                {block.apres}
              </ins>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

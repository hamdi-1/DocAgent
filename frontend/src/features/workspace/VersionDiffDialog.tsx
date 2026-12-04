import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { Dialog } from '../../design-system/Dialog'
import { ErrorState, LoadingState } from '../../design-system/StatePanel'
import { api, type Version } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { DiffView } from './DiffView'

export function VersionDiffDialog({
  open,
  onOpenChange,
  docId,
  versions,
  defaultFrom,
  defaultTo,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  docId: string
  versions: Version[]
  defaultFrom: number
  defaultTo: number
}) {
  const [fromVersion, setFromVersion] = useState(defaultFrom)
  const [toVersion, setToVersion] = useState(defaultTo)

  const validComparison = fromVersion !== toVersion && fromVersion >= 1 && toVersion >= 1

  const diffQuery = useQuery({
    queryKey: ['version-diff', docId, fromVersion, toVersion],
    queryFn: () => api.getVersionDiff(docId, fromVersion, toVersion),
    enabled: open && validComparison,
  })

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      size="xl"
      title="Comparer deux versions du document"
      description="Les versions originales sont conservées immuables. Vérifiez précisément ce qui a changé."
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-end gap-3 rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] p-3.5">
          <div className="min-w-[160px] flex-1">
            <label
              htmlFor="diff-from-version"
              className="mb-1 block text-[11.5px] font-semibold text-[var(--text-secondary)]"
            >
              Version de référence (avant)
            </label>
            <select
              id="diff-from-version"
              value={fromVersion}
              onChange={(event) => setFromVersion(Number(event.target.value))}
              className="h-9.5 w-full rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] px-2.5 text-[13px]"
            >
              {versions.map((v) => (
                <option key={v.version} value={v.version}>
                  Version {v.version} — {formatDateTime(v.cree_le)}
                </option>
              ))}
            </select>
          </div>

          <ArrowRight size={17} className="mb-2.5 hidden text-[var(--text-muted)] sm:block" />

          <div className="min-w-[160px] flex-1">
            <label
              htmlFor="diff-to-version"
              className="mb-1 block text-[11.5px] font-semibold text-[var(--text-secondary)]"
            >
              Version comparée (après)
            </label>
            <select
              id="diff-to-version"
              value={toVersion}
              onChange={(event) => setToVersion(Number(event.target.value))}
              className="h-9.5 w-full rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] px-2.5 text-[13px]"
            >
              {versions.map((v) => (
                <option key={v.version} value={v.version}>
                  Version {v.version} — {formatDateTime(v.cree_le)}
                </option>
              ))}
            </select>
          </div>
        </div>

        {!validComparison ? (
          <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-4 py-3 text-[13px] text-[var(--text-secondary)]">
            Sélectionnez deux numéros de version différents pour afficher les différences.
          </p>
        ) : diffQuery.isPending ? (
          <LoadingState label="Calcul des différences entre les deux versions…" />
        ) : diffQuery.isError ? (
          <ErrorState error={diffQuery.error} retry={() => void diffQuery.refetch()} />
        ) : (
          <DiffView blocs={diffQuery.data.blocs} />
        )}
      </div>
    </Dialog>
  )
}

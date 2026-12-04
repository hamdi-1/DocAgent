import { cn } from '../lib/cn'

function Bar({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        'animate-pulse rounded-md bg-[var(--bg-subtle)]',
        className,
      )}
    />
  )
}

export function DocumentListSkeleton() {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="Chargement des documents"
      className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3"
    >
      {[0, 1, 2].map((index) => (
        <div
          key={index}
          className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-5"
        >
          <div className="flex items-center justify-between">
            <Bar className="h-9 w-9 rounded-lg" />
            <Bar className="h-5 w-14 rounded-full" />
          </div>
          <Bar className="mt-5 h-5 w-3/4" />
          <Bar className="mt-2.5 h-3.5 w-1/2" />
          <div className="mt-6 flex items-center justify-between border-t border-[var(--border-subtle)] pt-3">
            <Bar className="h-3.5 w-20" />
            <Bar className="h-3.5 w-16" />
          </div>
        </div>
      ))}
    </div>
  )
}

export function ReaderSkeleton() {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="Chargement du contenu du document"
      className="mx-auto max-w-[68ch] space-y-5 py-6"
    >
      <Bar className="h-7 w-2/3" />
      <div className="space-y-2.5">
        <Bar className="h-4 w-full" />
        <Bar className="h-4 w-11/12" />
        <Bar className="h-4 w-4/5" />
      </div>
      <div className="space-y-2.5 pt-3">
        <Bar className="h-4 w-full" />
        <Bar className="h-4 w-10/12" />
        <Bar className="h-4 w-3/4" />
      </div>
    </div>
  )
}

export function PanelListSkeleton({ count = 3 }: { count?: number }) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="Chargement des éléments"
      className="space-y-3"
    >
      {Array.from({ length: count }).map((_, index) => (
        <div
          key={index}
          className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4"
        >
          <div className="flex gap-2">
            <Bar className="h-5 w-16 rounded-full" />
            <Bar className="h-5 w-20 rounded-full" />
          </div>
          <Bar className="mt-3 h-4 w-4/5" />
          <Bar className="mt-2 h-3.5 w-full" />
        </div>
      ))}
    </div>
  )
}

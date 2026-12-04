import { AlertCircle, FileText, Info, LoaderCircle, RefreshCw, WifiOff } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { ApiError } from '../lib/api'
import { cn } from '../lib/cn'
import { Button } from './Button'

export function ErrorState({
  error,
  retry,
  title,
  className,
}: {
  error: unknown
  retry?: () => void
  title?: string
  className?: string
}) {
  const isNetwork =
    error instanceof ApiError &&
    (error.code === 'RESEAU_INDISPONIBLE' || error.status === 502 || error.status === 504)
  const message =
    error instanceof ApiError
      ? error.message
      : 'Le service est momentanément indisponible. Vérifiez la connexion au backend.'

  const Icon = isNetwork ? WifiOff : AlertCircle

  return (
    <div
      role="alert"
      className={cn(
        'flex items-start gap-3 rounded-xl border border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] px-4 py-3.5 text-[var(--status-rejected)]',
        className,
      )}
    >
      <Icon size={18} className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">
        <strong className="block text-[13.5px] font-semibold">
          {title ?? (isNetwork ? 'Backend inaccessible' : 'Impossible de charger les données')}
        </strong>
        <p className="mt-1 text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {message}
        </p>
        {retry && (
          <div className="mt-3">
            <Button variant="secondary" size="sm" onClick={retry}>
              <RefreshCw size={14} />
              Réessayer
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}

export function EmptyState({
  icon: Icon = FileText,
  title,
  description,
  action,
  compact = false,
  className,
}: {
  icon?: ComponentType<{ size?: number; className?: string }>
  title: string
  description: string
  action?: ReactNode
  compact?: boolean
  className?: string
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-surface)] text-center',
        compact ? 'px-5 py-8' : 'min-h-[220px] px-6 py-12',
        className,
      )}
    >
      <div className="mb-3 grid h-10 w-10 place-items-center rounded-lg bg-[var(--accent-ai-soft)] text-[var(--accent-ai)]">
        <Icon size={20} />
      </div>
      <strong className="text-[14.5px] font-semibold text-[var(--text-primary)]">{title}</strong>
      <p className="mt-1.5 max-w-[400px] text-[13px] leading-relaxed text-[var(--text-secondary)]">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function LoadingState({
  label = 'Chargement…',
  className,
}: {
  label?: string
  className?: string
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'flex min-h-[120px] items-center justify-center gap-2.5 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] px-5 py-6 text-[13px] text-[var(--text-secondary)]',
        className,
      )}
    >
      <LoaderCircle size={17} className="animate-spin text-[var(--accent-primary)]" />
      <span>{label}</span>
    </div>
  )
}

export function InlineNotice({
  tone = 'info',
  title,
  children,
  className,
}: {
  tone?: 'info' | 'warning' | 'ai' | 'success'
  title?: string
  children: ReactNode
  className?: string
}) {
  const styles = {
    info: 'border-[var(--border-default)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]',
    warning:
      'border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] text-[var(--status-pending)]',
    ai: 'border-[var(--accent-ai-border)] bg-[var(--accent-ai-soft)] text-[var(--accent-ai)]',
    success:
      'border-[var(--status-accepted-border)] bg-[var(--status-accepted-bg)] text-[var(--status-accepted)]',
  }[tone]

  return (
    <div
      className={cn(
        'flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-[12.5px] leading-relaxed',
        styles,
        className,
      )}
    >
      <Info size={15} className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">
        {title && <strong className="block font-semibold">{title}</strong>}
        <div className={title ? 'mt-0.5 text-[var(--text-secondary)]' : ''}>{children}</div>
      </div>
    </div>
  )
}

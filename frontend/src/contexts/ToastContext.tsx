import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'
import { ToastContext, type ToastItem, type ToastTone } from './toast'
import { cn } from '../lib/cn'

const TONE_STYLES: Record<ToastTone, string> = {
  info: 'border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-primary)]',
  success: 'border-[var(--status-accepted-border)] bg-[var(--status-accepted-bg)] text-[var(--status-accepted)]',
  warning: 'border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] text-[var(--status-pending)]',
  error: 'border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] text-[var(--status-rejected)]',
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])

  const dismiss = useCallback((id: string) => {
    setItems((current) => current.filter((item) => item.id !== id))
  }, [])

  const notify = useCallback(
    (toast: Omit<ToastItem, 'id'>) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
      setItems((current) => [...current.slice(-3), { ...toast, id }])
      const duration = toast.tone === 'error' ? 7000 : 4200
      window.setTimeout(() => dismiss(id), duration)
    },
    [dismiss],
  )

  const value = useMemo(() => ({ notify }), [notify])

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        className="pointer-events-none fixed bottom-4 inset-inline-end-4 z-50 flex w-[min(380px,calc(100vw-24px))] flex-col gap-2"
        aria-live="polite"
        aria-relevant="additions"
      >
        {items.map((item) => (
          <div
            key={item.id}
            role={item.tone === 'error' ? 'alert' : 'status'}
            className={cn(
              'pointer-events-auto flex items-start gap-2.5 rounded-lg border px-3.5 py-3 shadow-[var(--shadow-overlay)] transition-all',
              TONE_STYLES[item.tone],
            )}
          >
            <span className="mt-0.5 shrink-0">
              {item.tone === 'success' ? (
                <CheckCircle2 size={17} />
              ) : item.tone === 'error' || item.tone === 'warning' ? (
                <AlertCircle size={17} />
              ) : (
                <Info size={17} />
              )}
            </span>
            <div className="min-w-0 flex-1 text-[13px] leading-snug">
              <strong className="block font-semibold">{item.title}</strong>
              {item.description && (
                <p className="mt-0.5 text-[12px] opacity-90">{item.description}</p>
              )}
            </div>
            <button
              type="button"
              onClick={() => dismiss(item.id)}
              aria-label="Fermer la notification"
              className="grid h-6 w-6 shrink-0 place-items-center rounded-md opacity-70 hover:opacity-100"
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

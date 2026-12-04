import * as RadixDialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '../lib/cn'

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  size = 'md',
  preventClose = false,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description?: string
  children: ReactNode
  size?: 'md' | 'lg' | 'xl'
  preventClose?: boolean
}) {
  const widthClass = {
    md: 'w-[min(560px,calc(100vw-24px))]',
    lg: 'w-[min(760px,calc(100vw-24px))]',
    xl: 'w-[min(960px,calc(100vw-24px))]',
  }[size]

  return (
    <RadixDialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next && preventClose) return
        onOpenChange(next)
      }}
    >
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[2px]" />
        <RadixDialog.Content
          className={cn(
            'fixed left-1/2 top-1/2 z-50 flex max-h-[min(86vh,780px)] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-overlay)]',
            widthClass,
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-[var(--border-default)] px-5 py-4">
            <div className="min-w-0">
              <RadixDialog.Title className="text-[15.5px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                {title}
              </RadixDialog.Title>
              {description && (
                <RadixDialog.Description className="mt-1 text-[12.5px] text-[var(--text-secondary)]">
                  {description}
                </RadixDialog.Description>
              )}
            </div>
            <RadixDialog.Close asChild>
              <button
                type="button"
                disabled={preventClose}
                aria-label="Fermer la fenêtre"
                className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] disabled:opacity-40"
              >
                <X size={17} />
              </button>
            </RadixDialog.Close>
          </div>
          <div className="overflow-y-auto px-5 py-4">{children}</div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  )
}

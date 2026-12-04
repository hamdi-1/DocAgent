import { cva, type VariantProps } from 'class-variance-authority'
import type { ReactNode } from 'react'
import { cn } from '../lib/cn'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11.5px] font-medium leading-tight whitespace-nowrap',
  {
    variants: {
      tone: {
        neutral:
          'border-[var(--status-neutral-border)] bg-[var(--status-neutral-bg)] text-[var(--status-neutral)]',
        primary:
          'border-transparent bg-[var(--accent-primary-soft)] text-[var(--accent-primary)]',
        ai:
          'border-[var(--accent-ai-border)] bg-[var(--accent-ai-soft)] text-[var(--accent-ai)]',
        pending:
          'border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] text-[var(--status-pending)]',
        accepted:
          'border-[var(--status-accepted-border)] bg-[var(--status-accepted-bg)] text-[var(--status-accepted)]',
        rejected:
          'border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] text-[var(--status-rejected)]',
      },
    },
    defaultVariants: {
      tone: 'neutral',
    },
  },
)

export type BadgeTone = NonNullable<VariantProps<typeof badgeVariants>['tone']>

export function Badge({
  children,
  tone = 'neutral',
  className,
}: {
  children: ReactNode
  tone?: BadgeTone
  className?: string
}) {
  return <span className={cn(badgeVariants({ tone }), className)}>{children}</span>
}

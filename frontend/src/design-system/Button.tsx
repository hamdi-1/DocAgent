import { cva, type VariantProps } from 'class-variance-authority'
import type { ButtonHTMLAttributes } from 'react'
import { cn } from '../lib/cn'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 rounded-lg border font-semibold transition-colors duration-[120ms] disabled:opacity-50 select-none whitespace-nowrap',
  {
    variants: {
      variant: {
        primary:
          'border-transparent bg-[var(--accent-primary)] text-[var(--accent-primary-fg)] hover:bg-[var(--accent-primary-hover)] shadow-[var(--shadow-xs)]',
        secondary:
          'border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] hover:border-[var(--border-strong)] shadow-[var(--shadow-xs)]',
        ghost:
          'border-transparent bg-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]',
        ai:
          'border-[var(--accent-ai-border)] bg-[var(--accent-ai-soft)] text-[var(--accent-ai)] hover:brightness-95',
        success:
          'border-[var(--status-accepted-border)] bg-[var(--status-accepted-bg)] text-[var(--status-accepted)] hover:brightness-95',
        danger:
          'border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] text-[var(--status-rejected)] hover:brightness-95',
      },
      size: {
        sm: 'h-8 px-2.5 text-[12px]',
        md: 'h-9.5 px-3.5 text-[13px]',
        lg: 'h-11 px-4.5 text-[14px]',
        icon: 'h-8.5 w-8.5 p-0',
      },
    },
    defaultVariants: {
      variant: 'primary',
      size: 'md',
    },
  },
)

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof buttonVariants>

export function Button({
  className,
  variant,
  size,
  type = 'button',
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  )
}

import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  BookOpen,
  ChevronRight,
  FileText,
  GitCompareArrows,
  Menu,
  Monitor,
  Moon,
  Settings,
  Sparkles,
  Sun,
  X,
} from 'lucide-react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useTheme, type Theme } from '../contexts/theme'
import { api } from '../lib/api'
import { cn } from '../lib/cn'
import { labelModeTraitement } from '../lib/format'
import { Tooltip } from '../design-system/Tooltip'

function ThemeSwitcher({ compact = false }: { compact?: boolean }) {
  const { theme, setTheme } = useTheme()
  const options: { value: Theme; label: string; icon: typeof Sun }[] = [
    { value: 'light', label: 'Clair', icon: Sun },
    { value: 'system', label: 'Système', icon: Monitor },
    { value: 'dark', label: 'Sombre', icon: Moon },
  ]

  return (
    <div
      role="radiogroup"
      aria-label="Apparence de l’interface"
      className={cn(
        'inline-flex items-center gap-0.5 rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)] p-0.5',
        compact && 'w-full justify-between',
      )}
    >
      {options.map(({ value, label, icon: Icon }) => {
        const active = theme === value
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={`Thème ${label}`}
            onClick={() => setTheme(value)}
            className={cn(
              'inline-flex items-center justify-center gap-1.5 rounded-full transition-colors duration-[120ms]',
              compact ? 'flex-1 px-2.5 py-1.5 text-[12px] font-medium' : 'h-7 w-7',
              active
                ? 'bg-[var(--accent-primary)] text-[var(--accent-primary-fg)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]',
            )}
          >
            <Icon size={14} />
            {compact && <span>{label}</span>}
          </button>
        )
      })}
    </div>
  )
}

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()

  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => api.getHealth(),
    refetchInterval: 30_000,
    retry: 0,
  })

  useEffect(() => {
    if (!mobileOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mobileOpen])

  const navItems = [
    { to: '/', label: 'Bibliothèque', icon: BookOpen, end: true },
    { to: '/analysis', label: 'Analyses', icon: Sparkles, end: false },
    { to: '/proposals', label: 'Propositions', icon: GitCompareArrows, end: false },
  ]

  const currentLabel = location.pathname.startsWith('/documents/')
    ? 'Atelier documentaire'
    : location.pathname === '/settings'
      ? 'Réglages'
      : location.pathname === '/analysis'
        ? 'Analyses'
        : location.pathname === '/proposals'
          ? 'Propositions'
          : 'Bibliothèque'

  const isWorkspaceRoute = location.pathname.startsWith('/documents/')

  const serviceStatus = health.isPending
    ? { label: 'Vérification…', dot: 'bg-[var(--status-pending)]', modes: '' }
    : health.isError
      ? { label: 'Backend hors ligne', dot: 'bg-[var(--status-rejected)]', modes: '' }
      : {
          label: health.data.statut === 'ok' ? 'Service connecté' : 'Service dégradé',
          dot:
            health.data.statut === 'ok'
              ? 'bg-[var(--status-accepted)]'
              : 'bg-[var(--status-pending)]',
          modes: health.data.modes_disponibles.map(labelModeTraitement).join(' · '),
        }

  return (
    <div className="flex min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <a href="#main-content" className="skip-link">
        Aller au contenu principal
      </a>

      {/* Navigation latérale (desktop + tiroir mobile) */}
      <aside
        aria-label="Navigation principale"
        className={cn(
          'fixed inset-y-0 inset-inline-start-0 z-40 flex w-[240px] flex-col border-e border-[var(--border-default)] bg-[var(--bg-surface)] px-3.5 py-5 transition-transform duration-[200ms] md:sticky md:top-0 md:h-screen md:translate-x-0',
          mobileOpen ? 'translate-x-0 shadow-[var(--shadow-overlay)]' : '-translate-x-full',
        )}
      >
        <div className="mb-7 flex items-center justify-between px-1.5">
          <Link
            to="/"
            onClick={() => setMobileOpen(false)}
            className="flex items-center gap-2.5"
          >
            <div className="grid h-8.5 w-8.5 place-items-center rounded-lg bg-[var(--accent-primary)] text-[var(--accent-primary-fg)] shadow-[var(--shadow-xs)]">
              <FileText size={17} />
            </div>
            <div className="leading-tight">
              <strong className="block text-[15.5px] font-bold tracking-[-0.025em]">
                DocAgent
              </strong>
              <span className="font-code text-[10.5px] tracking-[0.04em] text-[var(--text-muted)] uppercase">
                Atelier éditorial
              </span>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Fermer le menu"
            className="grid h-8 w-8 place-items-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] md:hidden"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="flex flex-col gap-1" aria-label="Vues principales">
          {navItems.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  'relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13.5px] font-medium transition-colors duration-[120ms]',
                  isActive
                    ? 'bg-[var(--accent-primary-soft)] font-semibold text-[var(--accent-primary)]'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]',
                )
              }
            >
              <Icon size={17} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="mt-auto space-y-3 pt-4">
          <div className="md:hidden">
            <ThemeSwitcher compact />
          </div>

          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2.5 text-[12px]">
            <div className="flex items-center gap-2">
              <span className={cn('h-2 w-2 shrink-0 rounded-full', serviceStatus.dot)} />
              <span className="font-medium text-[var(--text-primary)]">
                {serviceStatus.label}
              </span>
            </div>
            {serviceStatus.modes && (
              <p className="mt-1 text-[11.5px] text-[var(--text-muted)]">
                {serviceStatus.modes}
              </p>
            )}
          </div>

          <NavLink
            to="/settings"
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13.5px] font-medium transition-colors duration-[120ms]',
                isActive
                  ? 'bg-[var(--accent-primary-soft)] font-semibold text-[var(--accent-primary)]'
                  : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]',
              )
            }
          >
            <Settings size={17} />
            <span>Réglages</span>
          </NavLink>
        </div>
      </aside>

      {mobileOpen && (
        <button
          type="button"
          aria-label="Fermer le menu latéral"
          onClick={() => setMobileOpen(false)}
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
        />
      )}

      {/* Colonne principale */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-13.5 items-center justify-between gap-3 border-b border-[var(--border-default)] bg-[color-mix(in_srgb,var(--bg-canvas)_92%,transparent)] px-4 backdrop-blur-md md:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Ouvrir le menu de navigation"
              aria-expanded={mobileOpen}
              className="grid h-8.5 w-8.5 place-items-center rounded-lg text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] md:hidden"
            >
              <Menu size={19} />
            </button>
            <nav
              aria-label="Fil d’Ariane"
              className="flex min-w-0 items-center gap-1.5 text-[12.5px] text-[var(--text-muted)]"
            >
              <Link to="/" className="hover:text-[var(--text-primary)]">
                DocAgent
              </Link>
              <ChevronRight size={13} className="shrink-0 opacity-60" />
              <span className="truncate font-semibold text-[var(--text-primary)]">
                {currentLabel}
              </span>
            </nav>
          </div>

          <div className="flex items-center gap-2.5">
            <Tooltip content="Principe DocAgent : aucune modification n’est jamais appliquée sans votre validation explicite.">
              <span className="hidden items-center gap-1.5 rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--text-secondary)] lg:inline-flex">
                <span className="h-1.5 w-1.5 rounded-full bg-[var(--accent-ai)]" />
                Le système propose, l’humain décide
              </span>
            </Tooltip>
            <div className="hidden md:block">
              <ThemeSwitcher />
            </div>
            <Link
              to="/settings"
              aria-label="Ouvrir les réglages"
              className="grid h-8 w-8 place-items-center rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)] text-[11.5px] font-bold text-[var(--text-primary)] hover:border-[var(--border-strong)]"
            >
              DA
            </Link>
          </div>
        </header>

        <main
          id="main-content"
          className={cn(
            'flex-1',
            isWorkspaceRoute
              ? 'flex min-h-0 flex-col'
              : 'mx-auto w-full max-w-[1220px] px-4 py-7 sm:px-6 md:py-9',
          )}
        >
          <Outlet />
        </main>
      </div>
    </div>
  )
}

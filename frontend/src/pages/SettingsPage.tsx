import { useQuery } from '@tanstack/react-query'
import {
  Check,
  Monitor,
  Moon,
  RefreshCw,
  Server,
  ShieldCheck,
  Sun,
  Type,
} from 'lucide-react'
import { useTheme, type ReaderFont, type Theme } from '../contexts/theme'
import { Badge } from '../design-system/Badge'
import { Button } from '../design-system/Button'
import { api, getApiBaseDisplay } from '../lib/api'
import { cn } from '../lib/cn'
import { formatDateTime, labelModeTraitement } from '../lib/format'

export function SettingsPage() {
  const { theme, setTheme, readerFont, setReaderFont } = useTheme()

  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => api.getHealth(),
    retry: 0,
  })

  const themeOptions: {
    value: Theme
    label: string
    description: string
    icon: typeof Sun
  }[] = [
    {
      value: 'light',
      label: 'Clair',
      description: 'Surface papier minéral à contraste élevé, idéale en journée.',
      icon: Sun,
    },
    {
      value: 'system',
      label: 'Système',
      description: 'Suit automatiquement les préférences de votre appareil.',
      icon: Monitor,
    },
    {
      value: 'dark',
      label: 'Sombre',
      description: 'Surface ardoise apaisante pour réduire la fatigue visuelle.',
      icon: Moon,
    },
  ]

  const fontOptions: {
    value: ReaderFont
    label: string
    description: string
    previewClass: string
  }[] = [
    {
      value: 'editorial',
      label: 'Éditoriale (Serif)',
      description: 'Distingue immédiatement le texte source de l’interface d’analyse.',
      previewClass: 'font-editorial',
    },
    {
      value: 'sans',
      label: 'Moderne (Sans-serif)',
      description: 'Uniforme avec les panneaux d’outils, adaptée aux documents techniques.',
      previewClass: 'font-ui',
    },
  ]

  return (
    <div className="space-y-6">
      <header>
        <div className="font-code text-[11.5px] font-semibold tracking-[0.08em] text-[var(--accent-ai)] uppercase">
          Préférences & Diagnostic
        </div>
        <h1 className="mt-1 text-[26px] font-bold tracking-[-0.025em]">Réglages</h1>
        <p className="mt-1 max-w-[600px] text-[13.5px] text-[var(--text-secondary)]">
          Personnalisez le confort de lecture et vérifiez l’état réel de la connexion au
          service backend DocAgent.
        </p>
      </header>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Apparence */}
        <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] shadow-[var(--shadow-xs)]">
          <div className="border-b border-[var(--border-subtle)] px-5 py-4">
            <strong className="block text-[14.5px] font-semibold">Apparence</strong>
            <span className="text-[12.5px] text-[var(--text-secondary)]">
              Synchronisée instantanément dans toute l’interface et conservée localement.
            </span>
          </div>
          <div className="space-y-2 p-4" role="radiogroup" aria-label="Thème de l’interface">
            {themeOptions.map(({ value, label, description, icon: Icon }) => {
              const active = theme === value
              return (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => setTheme(value)}
                  className={cn(
                    'flex w-full items-center gap-3.5 rounded-lg border px-3.5 py-3 text-start transition-colors',
                    active
                      ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)]'
                      : 'border-[var(--border-subtle)] hover:bg-[var(--bg-subtle)]',
                  )}
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[var(--bg-surface)] text-[var(--accent-primary)] shadow-[var(--shadow-xs)]">
                    <Icon size={17} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <strong className="block text-[13.5px] font-semibold">{label}</strong>
                    <span className="block text-[12px] text-[var(--text-secondary)]">
                      {description}
                    </span>
                  </span>
                  {active && <Check size={17} className="shrink-0 text-[var(--accent-primary)]" />}
                </button>
              )
            })}
          </div>
        </section>

        {/* Typographie du lecteur */}
        <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] shadow-[var(--shadow-xs)]">
          <div className="flex items-start justify-between border-b border-[var(--border-subtle)] px-5 py-4">
            <div>
              <strong className="block text-[14.5px] font-semibold">
                Typographie de lecture
              </strong>
              <span className="text-[12.5px] text-[var(--text-secondary)]">
                Appliquée au texte source dans l’atelier documentaire.
              </span>
            </div>
            <Type size={18} className="text-[var(--accent-ai)]" />
          </div>
          <div className="space-y-2 p-4" role="radiogroup" aria-label="Police du lecteur">
            {fontOptions.map(({ value, label, description, previewClass }) => {
              const active = readerFont === value
              return (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => setReaderFont(value)}
                  className={cn(
                    'flex w-full items-center gap-3.5 rounded-lg border px-3.5 py-3 text-start transition-colors',
                    active
                      ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)]'
                      : 'border-[var(--border-subtle)] hover:bg-[var(--bg-subtle)]',
                  )}
                >
                  <span
                    className={cn(
                      'grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[var(--bg-surface)] text-[16px] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-xs)]',
                      previewClass,
                    )}
                  >
                    Aa
                  </span>
                  <span className="min-w-0 flex-1">
                    <strong className="block text-[13.5px] font-semibold">{label}</strong>
                    <span className="block text-[12px] text-[var(--text-secondary)]">
                      {description}
                    </span>
                  </span>
                  {active && <Check size={17} className="shrink-0 text-[var(--accent-primary)]" />}
                </button>
              )
            })}
          </div>
        </section>

        {/* Diagnostic de connexion backend */}
        <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] shadow-[var(--shadow-xs)] lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-4">
            <div className="flex items-center gap-2.5">
              <Server size={18} className="text-[var(--accent-primary)]" />
              <div>
                <strong className="block text-[14.5px] font-semibold">
                  Connexion au service DocAgent
                </strong>
                <span className="text-[12.5px] text-[var(--text-secondary)]">
                  État temps réel via <code className="font-code">/v1/sante</code>
                </span>
              </div>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void health.refetch()}
              disabled={health.isFetching}
            >
              <RefreshCw size={14} className={health.isFetching ? 'animate-spin' : ''} />
              Vérifier
            </Button>
          </div>

          <div className="divide-y divide-[var(--border-subtle)] px-5">
            <InfoRow
              label="Statut du backend"
              value={
                health.isPending ? (
                  <Badge tone="pending">Vérification…</Badge>
                ) : health.isError ? (
                  <Badge tone="rejected">Inaccessible</Badge>
                ) : (
                  <Badge tone={health.data.statut === 'ok' ? 'accepted' : 'pending'}>
                    {health.data.statut === 'ok' ? 'Opérationnel' : 'Mode dégradé'}
                  </Badge>
                )
              }
            />
            <InfoRow
              label="Origine API configurée"
              value={<span className="font-code text-[12.5px]">{getApiBaseDisplay()}</span>}
            />
            <InfoRow
              label="Modes d’analyse disponibles"
              value={
                health.data ? (
                  <div className="flex flex-wrap justify-end gap-1.5">
                    {health.data.modes_disponibles.map((mode) => (
                      <Badge key={mode} tone={mode === 'complet' ? 'ai' : 'neutral'}>
                        {labelModeTraitement(mode)}
                      </Badge>
                    ))}
                  </div>
                ) : (
                  <span className="text-[var(--text-muted)]">—</span>
                )
              }
            />
            <InfoRow
              label="Dernière réponse serveur"
              value={
                health.data ? (
                  <span className="font-code text-[12px]">
                    {formatDateTime(health.data.horodatage)}
                  </span>
                ) : (
                  <span className="text-[var(--text-muted)]">Aucune réponse reçue</span>
                )
              }
            />
            <InfoRow
              label="Sécurité du jeton"
              value={
                <span className="inline-flex items-center gap-1.5 text-[12.5px] text-[var(--text-secondary)]">
                  <ShieldCheck size={14} className="text-[var(--status-accepted)]" />
                  En mémoire vive uniquement (jamais stocké en URL ni localStorage)
                </span>
              }
            />
          </div>
        </section>
      </div>
    </div>
  )
}

function InfoRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex flex-col justify-between gap-2 py-3.5 sm:flex-row sm:items-center">
      <span className="text-[13px] text-[var(--text-secondary)]">{label}</span>
      <div className="text-start sm:text-end">{value}</div>
    </div>
  )
}

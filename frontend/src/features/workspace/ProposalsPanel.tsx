import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertCircle,
  AlertTriangle,
  ArrowUpRight,
  Check,
  GitCompareArrows,
  History,
  Info,
  LoaderCircle,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useToast } from '../../contexts/toast'
import { Badge } from '../../design-system/Badge'
import { Button } from '../../design-system/Button'
import { Dialog } from '../../design-system/Dialog'
import { PanelListSkeleton } from '../../design-system/Skeleton'
import { EmptyState, ErrorState, InlineNotice } from '../../design-system/StatePanel'
import { Tooltip } from '../../design-system/Tooltip'
import {
  api,
  ApiError,
  type ApplyResult,
  type Document,
  type GroupeConflit,
  type Proposition,
} from '../../lib/api'
import { cn } from '../../lib/cn'
import {
  formatDateTime,
  labelCategorie,
  labelConfiance,
  labelEtatProposition,
  labelGravite,
  labelModeTraitement,
  labelTypeConflit,
  toneEtatProposition,
  toneGravite,
} from '../../lib/format'
import { DiffView } from './DiffView'

type Decision = 'accepter' | 'refuser' | 'remettre_en_attente'
type SnapshotApplication = { result: ApplyResult; version: number; ids: string[] }

const FILTER_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: 'Toutes' },
  { value: 'en_attente', label: 'En attente' },
  { value: 'acceptee', label: 'Acceptées' },
  { value: 'refusee', label: 'Refusées' },
  { value: 'appliquee', label: 'Appliquées' },
  { value: 'obsolete', label: 'Obsolètes' },
  { value: 'ecartee_par_verification', label: 'Écartées' },
]

export function ProposalsPanel({
  doc,
  proposals,
  conflictGroups,
  isPending,
  isError,
  error,
  hasNextPage,
  isFetchingNextPage,
  onFetchNextPage,
  onRetry,
  onJumpToSegment,
  onLaunchAnalysis,
  analysisPending,
  onVersionCreated,
}: {
  doc: Document
  proposals: Proposition[]
  conflictGroups: GroupeConflit[]
  isPending: boolean
  isError: boolean
  error: unknown
  hasNextPage: boolean
  isFetchingNextPage: boolean
  onFetchNextPage: () => void
  onRetry: () => void
  onJumpToSegment: (segmentId: string, extract: string | null) => void
  onLaunchAnalysis: () => void
  analysisPending: boolean
  onVersionCreated: (newVersion: number) => void
}) {
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const [filter, setFilter] = useState('')
  const [selected, setSelected] = useState<Proposition | null>(null)
  const [simulation, setSimulation] = useState<SnapshotApplication | null>(null)
  const [confirmationOpen, setConfirmationOpen] = useState(false)
  const [applicationResult, setApplicationResult] = useState<ApplyResult | null>(null)

  const accepted = proposals.filter((p) => p.etat === 'acceptee')
  const visibleProposals = filter ? proposals.filter((p) => p.etat === filter) : proposals
  const countByState = (state: string) =>
    state ? proposals.filter((p) => p.etat === state).length : proposals.length

  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: Decision }) =>
      api.decideProposal(id, { decision }),
    onSuccess: async (_updated, vars) => {
      setSelected(null)
      setSimulation(null)
      setApplicationResult(null)
      await queryClient.invalidateQueries({ queryKey: ['proposals', doc.doc_id] })
      const labels: Record<Decision, string> = {
        accepter: 'Proposition acceptée (non encore appliquée au document)',
        refuser: 'Proposition refusée',
        remettre_en_attente: 'Proposition remise en attente',
      }
      notify({
        tone: vars.decision === 'accepter' ? 'success' : 'info',
        title: labels[vars.decision],
      })
    },
    onError: (err) => {
      notify({
        tone: 'error',
        title: 'Décision refusée par le serveur',
        description: err instanceof ApiError ? err.message : 'Erreur inattendue.',
      })
    },
  })

  const preview = useMutation({
    mutationFn: async ({ version, ids }: { version: number; ids: string[] }) => {
      const result = await api.applyProposals(doc.doc_id, {
        version_attendue: version,
        propositions: ids,
        simulation: true,
      })
      if (!result.simulation) {
        throw new ApiError(
          0,
          'REPONSE_INVALIDE',
          'Le backend n’a pas confirmé le mode simulation.',
        )
      }
      return result
    },
    onSuccess: (result, variables) => {
      setSimulation({ result, version: variables.version, ids: variables.ids })
    },
  })

  const apply = useMutation({
    mutationFn: async ({ version, ids }: { version: number; ids: string[] }) => {
      const result = await api.applyProposals(doc.doc_id, {
        version_attendue: version,
        propositions: ids,
        simulation: false,
      })
      if (
        result.simulation ||
        !result.applicable ||
        !Number.isInteger(result.nouvelle_version) ||
        (result.nouvelle_version ?? 0) <= version
      ) {
        throw new ApiError(
          0,
          'REPONSE_INVALIDE',
          'Le backend n’a pas confirmé la création d’une nouvelle version.',
        )
      }
      return result
    },
    onSuccess: async (result) => {
      setConfirmationOpen(false)
      setApplicationResult(result)
      setSimulation(null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['documents'] }),
        queryClient.invalidateQueries({ queryKey: ['document', doc.doc_id] }),
        queryClient.invalidateQueries({ queryKey: ['versions', doc.doc_id] }),
        queryClient.invalidateQueries({ queryKey: ['version', doc.doc_id] }),
        queryClient.invalidateQueries({ queryKey: ['segments', doc.doc_id] }),
        queryClient.invalidateQueries({ queryKey: ['proposals', doc.doc_id] }),
        queryClient.invalidateQueries({ queryKey: ['conflicts', doc.doc_id] }),
      ])
      if (result.nouvelle_version) {
        onVersionCreated(result.nouvelle_version)
        notify({
          tone: 'success',
          title: `Version ${result.nouvelle_version} créée`,
          description: `${result.rapport.length} proposition(s) acceptée(s) appliquée(s) atomiquement.`,
        })
      }
    },
  })

  const simulationMatchesCurrent = Boolean(
    simulation &&
      simulation.version === doc.version_courante &&
      simulation.ids.length === accepted.length &&
      simulation.ids.every((id) => accepted.some((p) => p.proposition_id === id)),
  )

  const startPreview = () => {
    if (accepted.length === 0 || hasNextPage || preview.isPending || apply.isPending) return
    setApplicationResult(null)
    preview.mutate({
      version: doc.version_courante,
      ids: accepted.map((p) => p.proposition_id),
    })
  }

  const confirmApplication = () => {
    if (!simulationMatchesCurrent || !simulation?.result.applicable || apply.isPending) return
    apply.mutate({ version: simulation.version, ids: simulation.ids })
  }

  return (
    <div className="flex h-full flex-col">
      {/* Filtres d'état */}
      <div className="border-b border-[var(--border-subtle)] p-3.5">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filtrer par état">
          {FILTER_OPTIONS.map((opt) => {
            const count = countByState(opt.value)
            const active = filter === opt.value
            if (opt.value && count === 0 && !active) return null
            return (
              <button
                key={opt.value || 'all'}
                type="button"
                onClick={() => setFilter(opt.value)}
                aria-pressed={active}
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] font-medium transition-colors',
                  active
                    ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)] text-[var(--accent-primary)]'
                    : 'border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:border-[var(--border-strong)]',
                )}
              >
                <span>{opt.label}</span>
                <span className="font-code text-[11px] opacity-80">{count}</span>
              </button>
            )
          })}
        </div>
      </div>

      {/* Corps scrollable */}
      <div className="flex-1 space-y-3.5 overflow-y-auto p-4">
        {conflictGroups.length > 0 && (
          <div className="space-y-2">
            {conflictGroups.map((group) => (
              <div
                key={group.groupe_id}
                className="rounded-xl border border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] p-3 text-[12px]"
              >
                <div className="flex items-center gap-2 font-semibold text-[var(--status-pending)]">
                  <ShieldAlert size={15} className="shrink-0" />
                  <span>
                    {labelTypeConflit(group.type)} ({group.propositions.length} propositions)
                  </span>
                </div>
                <p className="mt-1 text-[var(--text-secondary)]">
                  {group.recommandation?.motif ||
                    'Ces propositions ciblent le même passage : choisissez-en au plus une avant simulation.'}
                </p>
              </div>
            ))}
          </div>
        )}

        {applicationResult && (
          <section
            aria-live="polite"
            className="rounded-xl border border-[var(--status-accepted-border)] bg-[var(--status-accepted-bg)] p-4"
          >
            <Badge tone="accepted">Nouvelle version créée</Badge>
            <strong className="mt-2 block text-[14.5px] font-semibold text-[var(--text-primary)]">
              Version {applicationResult.nouvelle_version} enregistrée
            </strong>
            <p className="mt-1 text-[12.5px] text-[var(--text-secondary)]">
              {applicationResult.rapport.length} proposition(s) appliquée(s). La version
              précédente reste consultable dans le sélecteur de versions.
            </p>
          </section>
        )}

        {decide.isError && <ErrorState error={decide.error} retry={() => decide.reset()} />}
        {preview.isError && <ErrorState error={preview.error} retry={() => preview.reset()} />}
        {apply.isError && !confirmationOpen && (
          <ApplicationError
            error={apply.error}
            onRetryPreview={() => {
              apply.reset()
              startPreview()
            }}
          />
        )}

        {/* Panneau de simulation active */}
        {simulation && simulationMatchesCurrent && (
          <section
            aria-live="polite"
            className="space-y-3 rounded-xl border border-[var(--status-accepted-border)] bg-[var(--bg-surface)] p-4 shadow-[var(--shadow-sm)]"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Badge tone={simulation.result.applicable ? 'accepted' : 'pending'}>
                {simulation.result.applicable
                  ? 'Simulation prête — aucune écriture effectuée'
                  : 'Simulation refusée'}
              </Badge>
              <span className="font-code text-[11px] text-[var(--text-muted)]">
                Base v{simulation.result.diff?.version_source ?? simulation.version}
              </span>
            </div>

            <div className="space-y-1.5">
              {simulation.result.rapport.map((item) => (
                <div
                  key={item.proposition_id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[12px]"
                >
                  <span className="truncate font-code text-[11px] text-[var(--text-secondary)]">
                    {item.proposition_id}
                  </span>
                  <Badge tone={item.applicable ? 'accepted' : 'rejected'}>
                    {item.applicable ? 'Applicable' : item.codes_refus.join(', ')}
                  </Badge>
                </div>
              ))}
            </div>

            {simulation.result.diff && (
              <DiffView blocs={simulation.result.diff.blocs} compact />
            )}

            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              <Button
                variant="secondary"
                size="sm"
                onClick={startPreview}
                disabled={preview.isPending || apply.isPending}
              >
                Actualiser
              </Button>
              <Button
                size="sm"
                onClick={() => setConfirmationOpen(true)}
                disabled={
                  !simulation.result.applicable ||
                  !simulationMatchesCurrent ||
                  apply.isPending
                }
              >
                <Check size={14} />
                Appliquer réellement (v{doc.version_courante + 1})
              </Button>
            </div>
          </section>
        )}

        {/* Liste des propositions */}
        {isPending ? (
          <PanelListSkeleton count={3} />
        ) : isError ? (
          <ErrorState error={error} retry={onRetry} />
        ) : visibleProposals.length === 0 ? (
          <EmptyState
            compact
            icon={GitCompareArrows}
            title={
              proposals.length === 0
                ? 'Aucune proposition pour ce document'
                : 'Aucune proposition dans cet état'
            }
            description={
              proposals.length === 0
                ? 'Lancez une analyse pour générer des propositions appuyées sur des preuves.'
                : 'Sélectionnez un autre filtre ci-dessus pour consulter les autres propositions.'
            }
            action={
              proposals.length === 0 ? (
                <Button onClick={onLaunchAnalysis} disabled={analysisPending}>
                  <Sparkles size={15} />
                  Lancer l’analyse
                </Button>
              ) : (
                <Button variant="secondary" size="sm" onClick={() => setFilter('')}>
                  Voir toutes les propositions
                </Button>
              )
            }
          />
        ) : (
          <div className="space-y-3">
            {visibleProposals.map((proposal) => (
              <ProposalCard
                key={proposal.proposition_id}
                proposal={proposal}
                busy={decide.isPending}
                onInspect={() => setSelected(proposal)}
                onJump={() => {
                  const segId = proposal.segment_id || proposal.preuves[0]?.segment_id
                  if (segId) {
                    onJumpToSegment(
                      segId,
                      proposal.extrait_original || proposal.preuves[0]?.extrait || null,
                    )
                  }
                }}
                onDecide={(decision) =>
                  decide.mutate({ id: proposal.proposition_id, decision })
                }
              />
            ))}
          </div>
        )}

        {hasNextPage && (
          <div className="flex flex-col items-start justify-between gap-2 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3 text-[12px]">
            <span className="text-[var(--text-secondary)]">
              {proposals.length} propositions chargées. Chargez la suite avant de simuler
              l’application.
            </span>
            <Button
              variant="secondary"
              size="sm"
              onClick={onFetchNextPage}
              disabled={isFetchingNextPage}
            >
              {isFetchingNextPage ? 'Chargement…' : 'Charger les suivantes'}
            </Button>
          </div>
        )}
      </div>

      {/* Barre d'action fixe en bas pour lancer la simulation */}
      <div className="border-t border-[var(--border-default)] bg-[var(--bg-surface)] p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-[12px]">
            <strong className="block font-semibold text-[var(--text-primary)]">
              {accepted.length} proposition{accepted.length > 1 ? 's' : ''} acceptée
              {accepted.length > 1 ? 's' : ''}
            </strong>
            <span className="text-[var(--text-muted)]">
              {accepted.length === 0
                ? 'Acceptez au moins une proposition pour prévisualiser le diff.'
                : `Base : version ${doc.version_courante}`}
            </span>
          </div>
          <Button
            variant={accepted.length > 0 ? 'primary' : 'secondary'}
            size="sm"
            onClick={startPreview}
            disabled={
              accepted.length === 0 || hasNextPage || preview.isPending || apply.isPending
            }
          >
            {preview.isPending ? (
              <>
                <LoaderCircle size={14} className="animate-spin" />
                Simulation…
              </>
            ) : (
              <>
                <GitCompareArrows size={14} />
                Simuler le diff ({accepted.length})
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Modale de détail complet */}
      {selected && (
        <ProposalDetailDialog
          proposal={selected}
          busy={decide.isPending}
          onClose={() => setSelected(null)}
          onJump={(segId, extract) => {
            setSelected(null)
            onJumpToSegment(segId, extract)
          }}
          onDecide={(decision) =>
            decide.mutate({ id: selected.proposition_id, decision })
          }
        />
      )}

      {/* Modale de confirmation atomique */}
      <Dialog
        open={confirmationOpen}
        onOpenChange={(open) => {
          if (!open && !apply.isPending) setConfirmationOpen(false)
        }}
        title="Confirmer l’application réelle"
        description="Cette opération crée une nouvelle version immuable du document."
        preventClose={apply.isPending}
      >
        <div className="space-y-3.5 text-[13.5px] leading-relaxed text-[var(--text-secondary)]">
          <p>
            Vous allez appliquer{' '}
            <strong className="text-[var(--text-primary)]">
              {simulation?.ids.length ?? 0} proposition(s) acceptée(s)
            </strong>{' '}
            sur la version{' '}
            <strong className="text-[var(--text-primary)]">
              {simulation?.version ?? doc.version_courante}
            </strong>
            . Les propositions en attente ou refusées ne seront pas appliquées.
          </p>
          <InlineNotice tone="info">
            Le backend revérifie atomiquement les décisions, les hachages de segments et la
            version courante. En cas de conflit, aucune modification partielle n’est écrite.
          </InlineNotice>

          {apply.isError && <ApplicationDialogError error={apply.error} />}

          <div className="flex justify-end gap-2.5 pt-2">
            <Button
              variant="secondary"
              onClick={() => setConfirmationOpen(false)}
              disabled={apply.isPending}
            >
              Annuler
            </Button>
            <Button onClick={confirmApplication} disabled={apply.isPending}>
              {apply.isPending ? (
                <>
                  <LoaderCircle size={15} className="animate-spin" />
                  Application…
                </>
              ) : (
                <>
                  <Check size={15} />
                  Appliquer et créer v{doc.version_courante + 1}
                </>
              )}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  )
}

function ProposalCard({
  proposal,
  busy,
  onInspect,
  onJump,
  onDecide,
}: {
  proposal: Proposition
  busy: boolean
  onInspect: () => void
  onJump: () => void
  onDecide: (decision: Decision) => void
}) {
  const accentBorder = {
    en_attente: 'border-s-[var(--status-pending)]',
    acceptee: 'border-s-[var(--status-accepted)]',
    refusee: 'border-s-[var(--status-rejected)]',
    appliquee: 'border-s-[var(--accent-primary)]',
    obsolete: 'border-s-[var(--border-strong)]',
    ecartee_par_verification: 'border-s-[var(--border-strong)]',
  }[proposal.etat]

  const hasAnchor = Boolean(proposal.segment_id || proposal.preuves[0]?.segment_id)

  return (
    <article
      className={cn(
        'rounded-xl border border-[var(--border-default)] border-s-[3px] bg-[var(--bg-surface)] p-3.5 shadow-[var(--shadow-xs)]',
        accentBorder,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={toneEtatProposition(proposal.etat)}>
            {labelEtatProposition(proposal.etat)}
          </Badge>
          <Badge tone={toneGravite(proposal.gravite)}>
            {labelGravite(proposal.gravite)}
          </Badge>
          <Badge tone="neutral">{labelCategorie(proposal.categorie)}</Badge>
        </div>
        {hasAnchor && (
          <button
            type="button"
            onClick={onJump}
            className="inline-flex items-center gap-1 font-code text-[11px] font-medium text-[var(--accent-ai)] hover:underline"
          >
            Voir dans le texte
            <ArrowUpRight size={12} />
          </button>
        )}
      </div>

      {/* Mini avant / après */}
      <div className="mt-2.5 space-y-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-[12.5px]">
        {proposal.extrait_original && (
          <div className="text-[var(--status-rejected)]">
            <span className="me-1 font-code text-[11px] font-bold">−</span>
            <del className="opacity-90">{proposal.extrait_original}</del>
          </div>
        )}
        <div className="font-medium text-[var(--text-primary)]">
          <span className="me-1 font-code text-[11px] font-bold text-[var(--status-accepted)]">
            +
          </span>
          {proposal.texte_propose}
        </div>
      </div>

      <p className="mt-2 text-[12.5px] leading-relaxed text-[var(--text-secondary)]">
        {proposal.justification}
      </p>

      {proposal.portee === 'structurelle' && (
        <p className="mt-1.5 text-[11.5px] text-[var(--status-pending)]">
          Proposition structurelle (consultative — application automatique non activée).
        </p>
      )}

      {proposal.drapeaux_revue.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {proposal.drapeaux_revue.map((flag) => (
            <span
              key={flag}
              className="inline-flex items-center gap-1 rounded bg-[var(--status-pending-bg)] px-2 py-0.5 font-code text-[10.5px] text-[var(--status-pending)]"
            >
              <AlertTriangle size={11} />
              {flag}
            </span>
          ))}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-2.5">
        <button
          type="button"
          onClick={onInspect}
          className="text-[12px] font-medium text-[var(--text-secondary)] hover:text-[var(--accent-primary)] hover:underline"
        >
          Détails & preuves ({proposal.preuves.length})
        </button>

        <div className="flex items-center gap-1.5">
          {proposal.etat === 'en_attente' && (
            <>
              <Button
                size="sm"
                variant="success"
                disabled={busy}
                onClick={() => onDecide('accepter')}
              >
                <Check size={14} />
                Accepter
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => onDecide('refuser')}
              >
                <XCircle size={14} />
                Refuser
              </Button>
            </>
          )}
          {proposal.etat === 'acceptee' && (
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => onDecide('remettre_en_attente')}
            >
              <RotateCcw size={13} />
              Remettre en attente
            </Button>
          )}
        </div>
      </div>
    </article>
  )
}

function ProposalDetailDialog({
  proposal,
  busy,
  onClose,
  onJump,
  onDecide,
}: {
  proposal: Proposition
  busy: boolean
  onClose: () => void
  onJump: (segmentId: string, extract: string | null) => void
  onDecide: (decision: Decision) => void
}) {
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      size="lg"
      title="Détail de la proposition"
      description={`${proposal.proposition_id} · émise par ${proposal.agent_emetteur} sur la version ${proposal.version_base}`}
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={toneEtatProposition(proposal.etat)}>
            {labelEtatProposition(proposal.etat)}
          </Badge>
          <Badge tone={toneGravite(proposal.gravite)}>
            {labelGravite(proposal.gravite)}
          </Badge>
          <Badge tone="neutral">{labelCategorie(proposal.categorie)}</Badge>
          <Badge tone="neutral">
            {proposal.portee === 'structurelle' ? 'Portée structurelle' : 'Portée textuelle'}
          </Badge>
          <Tooltip content="Résumé des contrôles techniques passés (unicité de l’extrait, validité des identifiants de preuve). Ne constitue pas une garantie sémantique.">
            <span className="inline-flex cursor-help items-center gap-1 rounded-full border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2.5 py-0.5 text-[11.5px] text-[var(--text-secondary)]">
              <Info size={12} />
              {labelConfiance(proposal.niveau_confiance)}
            </span>
          </Tooltip>
          <Badge tone={proposal.mode_traitement === 'complet' ? 'ai' : 'neutral'}>
            {labelModeTraitement(proposal.mode_traitement)}
          </Badge>
        </div>

        <div className="space-y-2 rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] p-4">
          {proposal.extrait_original && (
            <div>
              <span className="font-code text-[11px] font-semibold text-[var(--status-rejected)] uppercase">
                Extrait original
              </span>
              <p className="mt-1 whitespace-pre-wrap text-[13.5px] text-[var(--text-primary)]">
                {proposal.extrait_original}
              </p>
            </div>
          )}
          <div className={proposal.extrait_original ? 'border-t border-[var(--border-subtle)] pt-2.5' : ''}>
            <span className="font-code text-[11px] font-semibold text-[var(--status-accepted)] uppercase">
              Texte proposé
            </span>
            <p className="mt-1 whitespace-pre-wrap text-[14px] font-medium text-[var(--text-primary)]">
              {proposal.texte_propose}
            </p>
          </div>
        </div>

        <div>
          <strong className="block text-[12.5px] font-semibold text-[var(--text-primary)]">
            Justification
          </strong>
          <p className="mt-1 text-[13.5px] leading-relaxed text-[var(--text-secondary)]">
            {proposal.justification}
          </p>
        </div>

        {proposal.detail_structurel && (
          <div className="rounded-xl border border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] p-3.5 text-[12.5px]">
            <strong className="block font-semibold text-[var(--status-pending)]">
              Détail structurel ({proposal.detail_structurel.operation})
            </strong>
            <p className="mt-1 text-[var(--text-secondary)]">
              {proposal.detail_structurel.apercu_structure}
            </p>
          </div>
        )}

        <div>
          <strong className="mb-2 block text-[12.5px] font-semibold text-[var(--text-primary)]">
            Preuves associées ({proposal.preuves.length})
          </strong>
          {proposal.preuves.length === 0 ? (
            <p className="text-[12.5px] text-[var(--text-muted)]">
              Aucune preuve externe requise pour cette proposition.
            </p>
          ) : (
            <div className="space-y-2">
              {proposal.preuves.map((proof, idx) => (
                <button
                  key={`${proof.segment_id}-${idx}`}
                  type="button"
                  onClick={() => onJump(proof.segment_id, proof.extrait)}
                  className="flex w-full items-start gap-2.5 rounded-lg border-s-2 border-s-[var(--accent-ai)] bg-[var(--accent-ai-soft)]/55 px-3 py-2 text-start text-[12.5px] hover:bg-[var(--accent-ai-soft)]"
                >
                  <span className="shrink-0 font-code text-[11px] font-semibold text-[var(--accent-ai)]">
                    {proof.segment_id}
                  </span>
                  <span className="min-w-0 flex-1 text-[var(--text-primary)]">
                    « {proof.extrait} »
                  </span>
                  <ArrowUpRight size={14} className="shrink-0 text-[var(--accent-ai)]" />
                </button>
              ))}
            </div>
          )}
        </div>

        {proposal.historique.length > 0 && (
          <div>
            <strong className="mb-2 flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--text-primary)]">
              <History size={14} />
              Historique des décisions
            </strong>
            <ul className="m-0 list-none space-y-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-[12px]">
              {proposal.historique.map((entry, idx) => (
                <li
                  key={`${entry.horodatage}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2"
                >
                  <span>
                    <strong className="font-medium text-[var(--text-primary)]">
                      {labelEtatProposition(entry.etat)}
                    </strong>{' '}
                    <span className="text-[var(--text-secondary)]">
                      ({entry.acteur} · {entry.motif})
                    </span>
                  </span>
                  <span className="font-code text-[11px] text-[var(--text-muted)]">
                    {formatDateTime(entry.horodatage)}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex flex-wrap justify-end gap-2 border-t border-[var(--border-subtle)] pt-3.5">
          {proposal.etat === 'en_attente' && (
            <>
              <Button
                variant="danger"
                disabled={busy}
                onClick={() => onDecide('refuser')}
              >
                <XCircle size={15} />
                Refuser
              </Button>
              <Button disabled={busy} onClick={() => onDecide('accepter')}>
                <Check size={15} />
                Accepter la proposition
              </Button>
            </>
          )}
          {proposal.etat === 'acceptee' && (
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => onDecide('remettre_en_attente')}
            >
              <RotateCcw size={15} />
              Remettre en attente
            </Button>
          )}
        </div>
      </div>
    </Dialog>
  )
}

function ApplicationError({
  error,
  onRetryPreview,
}: {
  error: unknown
  onRetryPreview: () => void
}) {
  const stale = error instanceof ApiError && error.code === 'VERSION_OBSOLETE'
  const refused = error instanceof ApiError && error.code === 'APPLICATION_REFUSEE'
  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-xl border border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] p-3.5 text-[var(--status-rejected)]"
    >
      <AlertCircle size={18} className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1 text-[12.5px]">
        <strong className="block font-semibold">
          {stale
            ? 'La version du document a changé'
            : refused
              ? 'Le backend a refusé l’application'
              : 'Application impossible'}
        </strong>
        <p className="mt-1 text-[var(--text-secondary)]">
          {error instanceof ApiError
            ? error.message
            : 'Une erreur inattendue est survenue.'}
        </p>
        {error instanceof ApiError &&
          error.details.map((detail, idx) => (
            <ApplicationErrorDetail detail={detail} key={idx} />
          ))}
        <div className="mt-2.5">
          <Button variant="secondary" size="sm" onClick={onRetryPreview}>
            Recalculer le diff
          </Button>
        </div>
      </div>
    </div>
  )
}

function ApplicationDialogError({ error }: { error: unknown }) {
  if (!(error instanceof ApiError)) {
    return (
      <p
        role="alert"
        className="rounded-lg border border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] px-3 py-2 text-[12.5px] text-[var(--status-rejected)]"
      >
        Échec de l’application. Aucune réussite n’est présumée.
      </p>
    )
  }
  return (
    <div
      role="alert"
      className="rounded-lg border border-[var(--status-rejected-border)] bg-[var(--status-rejected-bg)] px-3.5 py-2.5 text-[12.5px] text-[var(--status-rejected)]"
    >
      <strong className="font-code text-[11.5px]">{error.code}</strong>
      <p className="mt-0.5 text-[var(--text-secondary)]">{error.message}</p>
      {error.details.map((detail, idx) => (
        <ApplicationErrorDetail detail={detail} key={idx} />
      ))}
    </div>
  )
}

function ApplicationErrorDetail({ detail }: { detail: unknown }) {
  if (!detail || typeof detail !== 'object') return null
  const item = detail as { proposition_id?: unknown; codes_refus?: unknown }
  if (typeof item.proposition_id !== 'string' || !Array.isArray(item.codes_refus)) return null
  const codes = item.codes_refus.filter((c): c is string => typeof c === 'string')
  return (
    <p className="mt-1 font-code text-[11px] text-[var(--status-rejected)]">
      {item.proposition_id} : {codes.join(', ') || 'Refusée par validation'}
    </p>
  )
}

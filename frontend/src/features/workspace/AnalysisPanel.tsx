import {
  AlertTriangle,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  LoaderCircle,
  Sparkles,
} from 'lucide-react'
import { Badge } from '../../design-system/Badge'
import { Button } from '../../design-system/Button'
import { EmptyState, ErrorState, InlineNotice } from '../../design-system/StatePanel'
import type { Analyse } from '../../lib/api'
import { labelEtatAnalyse, labelModeTraitement } from '../../lib/format'

export function AnalysisPanel({
  activeVersion,
  analysis,
  isRunning,
  error,
  onRun,
  onJumpToSegment,
  onOpenProposals,
}: {
  activeVersion: number
  analysis: Analyse | null
  isRunning: boolean
  error: unknown
  onRun: () => void
  onJumpToSegment: (segmentId: string, extract: string) => void
  onOpenProposals: () => void
}) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border-subtle)] p-4">
        <div>
          <strong className="block text-[13.5px] font-semibold text-[var(--text-primary)]">
            Analyse multi-agents (v{activeVersion})
          </strong>
          <span className="text-[12px] text-[var(--text-secondary)]">
            Structure, rédaction, cohérence et vérification par preuves.
          </span>
        </div>
        <Button size="sm" onClick={onRun} disabled={isRunning}>
          {isRunning ? (
            <>
              <LoaderCircle size={14} className="animate-spin" />
              Analyse…
            </>
          ) : (
            <>
              <Sparkles size={14} />
              {analysis ? 'Relancer' : 'Analyser'}
            </>
          )}
        </Button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {error ? <ErrorState error={error} retry={onRun} /> : null}

        {!analysis && !isRunning ? (
          <EmptyState
            compact
            icon={Sparkles}
            title={`Prêt à analyser la version ${activeVersion}`}
            description="L’analyse inspecte le document, construit l’index de recherche et génère des constats ainsi que des propositions traçables."
            action={
              <Button onClick={onRun}>
                <Sparkles size={15} />
                Lancer l’analyse
              </Button>
            }
          />
        ) : null}

        {isRunning && !analysis ? (
          <div
            role="status"
            aria-live="polite"
            className="flex items-center gap-3 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 text-[13px] text-[var(--text-secondary)]"
          >
            <LoaderCircle size={17} className="animate-spin text-[var(--accent-primary)]" />
            <span>Exécution des agents d’analyse et indexation en cours…</span>
          </div>
        ) : null}

        {analysis ? (
          <>
            {/* Synthèse de l'analyse */}
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Badge tone={analysis.etat === 'terminee' ? 'accepted' : 'pending'}>
                  {labelEtatAnalyse(analysis.etat)}
                </Badge>
                <Badge tone={analysis.mode_traitement === 'complet' ? 'ai' : 'neutral'}>
                  {labelModeTraitement(analysis.mode_traitement)}
                </Badge>
              </div>

              <div className="mt-3.5 grid grid-cols-2 gap-2.5">
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2.5">
                  <span className="block text-[11px] text-[var(--text-muted)]">Constats</span>
                  <strong className="font-code text-[20px] font-bold text-[var(--text-primary)]">
                    {analysis.constats.length}
                  </strong>
                </div>
                <button
                  type="button"
                  onClick={onOpenProposals}
                  className="group rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2.5 text-start transition-colors hover:border-[var(--accent-primary)]"
                >
                  <span className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                    Propositions émises
                    <ArrowRight
                      size={12}
                      className="text-[var(--accent-primary)] transition-transform group-hover:translate-x-0.5"
                    />
                  </span>
                  <strong className="font-code text-[20px] font-bold text-[var(--accent-primary)]">
                    {analysis.propositions_emises}
                  </strong>
                </button>
              </div>

              {analysis.mode_traitement === 'heuristique' && (
                <InlineNotice tone="info" className="mt-3">
                  Résultats produits en mode heuristique déterministe (sans LLM), signalés
                  conformément à la transparence DocAgent.
                </InlineNotice>
              )}

              {analysis.bornes_atteintes.length > 0 && (
                <div className="mt-3 flex items-center gap-2 rounded-lg border border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] px-3 py-2 text-[12px] text-[var(--status-pending)]">
                  <AlertTriangle size={14} className="shrink-0" />
                  <span>Bornes atteintes : {analysis.bornes_atteintes.join(', ')}</span>
                </div>
              )}

              {analysis.taches.length > 0 && (
                <div className="mt-3.5 border-t border-[var(--border-subtle)] pt-3">
                  <span className="mb-2 block text-[11.5px] font-semibold text-[var(--text-secondary)]">
                    Tâches exécutées
                  </span>
                  <ul className="m-0 list-none space-y-1.5 p-0">
                    {analysis.taches.map((task) => (
                      <li
                        key={task.nom}
                        className="flex items-center justify-between gap-2 text-[12px]"
                      >
                        <span className="inline-flex items-center gap-1.5 text-[var(--text-primary)]">
                          <CheckCircle2
                            size={13}
                            className={
                              task.etat === 'terminee'
                                ? 'text-[var(--status-accepted)]'
                                : 'text-[var(--status-pending)]'
                            }
                          />
                          {task.nom}
                        </span>
                        <span className="font-code text-[11px] text-[var(--text-muted)]">
                          {task.etat}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* Synthèse du document */}
            {analysis.synthese ? (
              <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4">
                <h3 className="text-[12.5px] font-semibold tracking-[0.02em] text-[var(--text-secondary)] uppercase">
                  Synthèse
                </h3>
                <p className="mt-2 whitespace-pre-line text-[13px] leading-relaxed text-[var(--text-primary)]">
                  {analysis.synthese}
                </p>
              </div>
            ) : null}

            {/* Liste des constats */}
            <div className="space-y-3">
              <h3 className="text-[12.5px] font-semibold tracking-[0.02em] text-[var(--text-secondary)] uppercase">
                Constats et preuves ({analysis.constats.length})
              </h3>

              {analysis.constats.length === 0 ? (
                <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-3 text-[12.5px] text-[var(--text-secondary)]">
                  Aucun constat particulier relevé sur cette version.
                </p>
              ) : (
                analysis.constats.map((finding) => (
                  <article
                    key={finding.constat_id}
                    className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Badge tone="ai">{finding.agent_emetteur}</Badge>
                      {finding.propositions_liees.length > 0 && (
                        <button
                          type="button"
                          onClick={onOpenProposals}
                          className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-[var(--accent-primary)] hover:underline"
                        >
                          {finding.propositions_liees.length} proposition
                          {finding.propositions_liees.length > 1 ? 's' : ''} liée
                          {finding.propositions_liees.length > 1 ? 's' : ''}
                          <ArrowRight size={12} />
                        </button>
                      )}
                    </div>

                    <p className="mt-2.5 text-[13px] leading-relaxed text-[var(--text-primary)]">
                      {finding.description}
                    </p>

                    {finding.preuves.length > 0 && (
                      <div className="mt-2.5 space-y-1.5">
                        {finding.preuves.map((proof, idx) => (
                          <button
                            key={`${proof.segment_id}-${idx}`}
                            type="button"
                            onClick={() => onJumpToSegment(proof.segment_id, proof.extrait)}
                            className="group flex w-full items-start gap-2 rounded-lg border-s-2 border-s-[var(--accent-ai)] bg-[var(--accent-ai-soft)]/55 px-2.5 py-2 text-start text-[12px] transition-colors hover:bg-[var(--accent-ai-soft)]"
                          >
                            <span className="shrink-0 font-code text-[11px] font-semibold text-[var(--accent-ai)]">
                              {proof.segment_id}
                            </span>
                            <span className="min-w-0 flex-1 text-[var(--text-secondary)]">
                              « {proof.extrait} »
                            </span>
                            <ArrowUpRight
                              size={13}
                              className="mt-0.5 shrink-0 text-[var(--accent-ai)] opacity-70 group-hover:opacity-100"
                            />
                          </button>
                        ))}
                      </div>
                    )}
                  </article>
                ))
              )}
            </div>
          </>
        ) : null}
      </div>
    </div>
  )
}

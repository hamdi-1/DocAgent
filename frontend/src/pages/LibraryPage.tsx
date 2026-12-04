import { useRef, useState, type DragEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  Check,
  FilePlus2,
  FileText,
  FolderOpen,
  GitCompareArrows,
  LoaderCircle,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useToast } from '../contexts/toast'
import { Badge } from '../design-system/Badge'
import { Button } from '../design-system/Button'
import { Dialog } from '../design-system/Dialog'
import { DocumentListSkeleton } from '../design-system/Skeleton'
import { EmptyState, ErrorState } from '../design-system/StatePanel'
import { api, ApiError, type Document } from '../lib/api'
import { cn } from '../lib/cn'
import { formatDate, formatFileSize } from '../lib/format'

const SAMPLE_DEMO_CONTENT = `# Note de cadrage — Projet Horizon 2026

## 1. Objectifs généraux

Au jour d'aujourd'hui, le le projet Horizon vise à moderniser le portail documentaire de l'établissement avant le 15 juin 2025. Le budget global validé s'élève à 45 000 euros pour l'ensemble du lot initial.

Dans le but de faciliter la revue, ce dispositif permettra aux équipes pédagogiques de centraliser les comptes rendus, d'améliorer la qualité rédactionnelle des rapports et de tracer chaque révision.

## 2. Calendrier et jalons

La mise en service pilote est planifiée pour le 10 mai 2026. Cependant, la livraison finale du portail est fixée au 30 septembre 2026, ce qui nécessite de préciser l'échéance retenue avec le comité de pilotage.

Les tests utilisateurs seront conduits sur un panel de 25 personnes pendant trois semaines.

## 3. Budget et ressources

Le coût estimatif du lot initial est évalué à 52 000 euros, incluant l'hébergement et l'accompagnement. Il conviendra de vérifier cet écart budgétaire avant validation définitive.

## 4. Gouvernance

Chaque modification proposée par un outil d'assistance doit être accompagnée d'une preuve issue du texte source et soumise à l'acceptation explicite du responsable éditorial.
`

const WORKFLOW_STEPS = [
  {
    step: '01',
    title: 'Importer',
    description: 'Déposez un texte (.txt ou .md) ou utilisez l’exemple prêt à tester.',
    icon: Upload,
  },
  {
    step: '02',
    title: 'Analyser & chercher',
    description: 'Lancez l’analyse multi-agents et inspectez les passages pertinents.',
    icon: Sparkles,
  },
  {
    step: '03',
    title: 'Vérifier les preuves',
    description: 'Chaque constat et proposition pointe vers son segment exact.',
    icon: Search,
  },
  {
    step: '04',
    title: 'Simuler & valider',
    description: 'Contrôlez le diff avant d’appliquer et préservez chaque version.',
    icon: GitCompareArrows,
  },
]

export function LibraryPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { notify } = useToast()
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [filterText, setFilterText] = useState('')
  const [docToDelete, setDocToDelete] = useState<Document | null>(null)

  const docs = useQuery({
    queryKey: ['documents'],
    queryFn: () => api.listDocuments(),
  })

  const upload = useMutation({
    mutationFn: (file: File) => api.uploadDocument(file),
    onSuccess: (doc) => {
      setSelectedFile(null)
      void queryClient.invalidateQueries({ queryKey: ['documents'] })
      notify({
        tone: 'success',
        title: 'Document importé',
        description: `${doc.titre || 'Document'} (version ${doc.version_courante}) est prêt pour l’analyse.`,
      })
      navigate(`/documents/${encodeURIComponent(doc.doc_id)}`)
    },
    onError: (err) => {
      notify({
        tone: 'error',
        title: 'Échec de l’import',
        description:
          err instanceof ApiError ? err.message : 'Impossible d’importer ce fichier.',
      })
    },
  })

  const remove = useMutation({
    mutationFn: (docId: string) => api.deleteDocument(docId),
    onSuccess: () => {
      const deletedTitle = docToDelete?.titre || 'Document'
      setDocToDelete(null)
      void queryClient.invalidateQueries({ queryKey: ['documents'] })
      notify({
        tone: 'info',
        title: 'Document supprimé',
        description: `${deletedTitle} a été retiré de la session active.`,
      })
    },
    onError: (err) => {
      notify({
        tone: 'error',
        title: 'Suppression impossible',
        description: err instanceof ApiError ? err.message : 'Une erreur est survenue.',
      })
    },
  })

  const handleImportSample = () => {
    const file = new File([SAMPLE_DEMO_CONTENT], 'note-cadrage-horizon-2026.md', {
      type: 'text/markdown',
    })
    upload.mutate(file)
  }

  const handleFilePick = (file: File | null) => {
    if (!file) return
    setSelectedFile(file)
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragging(false)
    const dropped = event.dataTransfer.files?.[0] ?? null
    handleFilePick(dropped)
  }

  const allDocs = docs.data?.elements ?? []
  const filteredDocs = filterText.trim()
    ? allDocs.filter((doc) => {
        const needle = filterText.trim().toLowerCase()
        return (
          (doc.titre || '').toLowerCase().includes(needle) ||
          doc.doc_id.toLowerCase().includes(needle) ||
          doc.format_origine.toLowerCase().includes(needle)
        )
      })
    : allDocs

  return (
    <div className="space-y-8">
      {/* En-tête éditorial et découverte autonome */}
      <section className="rounded-2xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-6 shadow-[var(--shadow-xs)] md:p-8">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
          <div className="max-w-[650px]">
            <div className="mb-2.5 flex flex-wrap items-center gap-2">
              <Badge tone="ai">Atelier d’intelligence documentaire</Badge>
              <Badge tone="neutral">Revue traçable par preuves</Badge>
            </div>
            <h1 className="text-[26px] font-bold tracking-[-0.03em] text-[var(--text-primary)] sm:text-[32px]">
              Analysez vos documents. Gardez le contrôle de chaque mot.
            </h1>
            <p className="mt-2.5 text-[14.5px] leading-relaxed text-[var(--text-secondary)]">
              DocAgent segmente vos documents, détecte les incohérences et formule des
              propositions justifiées par des extraits sources. Aucune écriture n’a lieu
              sans simulation préalable et décision explicite de votre part.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <input
              ref={fileInputRef}
              type="file"
              accept=".txt,.md,text/plain,text/markdown"
              className="sr-only"
              onChange={(event) => {
                handleFilePick(event.target.files?.[0] ?? null)
                event.target.value = ''
              }}
            />
            <Button
              size="lg"
              onClick={() => fileInputRef.current?.click()}
              disabled={upload.isPending}
            >
              <Upload size={16} />
              Importer un document
            </Button>
            <Button
              variant="secondary"
              size="lg"
              onClick={handleImportSample}
              disabled={upload.isPending}
            >
              {upload.isPending ? (
                <>
                  <LoaderCircle size={16} className="animate-spin" />
                  Import en cours…
                </>
              ) : (
                <>
                  <FilePlus2 size={16} />
                  Tester avec un exemple
                </>
              )}
            </Button>
          </div>
        </div>

        {/* Frise pédagogique en 4 étapes pour prise en main autonome */}
        <div className="mt-6 grid grid-cols-1 gap-3 border-t border-[var(--border-subtle)] pt-6 sm:grid-cols-2 lg:grid-cols-4">
          {WORKFLOW_STEPS.map(({ step, title, description, icon: Icon }) => (
            <div
              key={step}
              className="flex items-start gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5"
            >
              <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[var(--bg-surface)] text-[var(--accent-primary)] shadow-[var(--shadow-xs)]">
                <Icon size={16} />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-code text-[11px] font-semibold text-[var(--accent-ai)]">
                    {step}
                  </span>
                  <strong className="text-[13px] font-semibold text-[var(--text-primary)]">
                    {title}
                  </strong>
                </div>
                <p className="mt-1 text-[12px] leading-snug text-[var(--text-secondary)]">
                  {description}
                </p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Zone de dépôt glisser-déposer + confirmation d'import */}
      <section aria-label="Zone d’import de document">
        <div
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={cn(
            'flex flex-col items-start justify-between gap-4 rounded-xl border border-dashed px-5 py-4 transition-colors duration-[150ms] sm:flex-row sm:items-center',
            dragging
              ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)]'
              : 'border-[var(--border-strong)] bg-[var(--bg-surface)]',
          )}
        >
          <div className="flex items-center gap-3">
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[var(--bg-subtle)] text-[var(--accent-primary)]">
              <Upload size={17} />
            </div>
            <div>
              <strong className="block text-[13.5px] font-semibold">
                {selectedFile
                  ? `Prêt à importer : ${selectedFile.name}`
                  : 'Glissez-déposez un fichier TXT ou Markdown ici'}
              </strong>
              <span className="text-[12.5px] text-[var(--text-secondary)]">
                {selectedFile
                  ? `${formatFileSize(selectedFile.size)} · Normalisation Unicode NFC et segmentation automatique`
                  : 'Formats pris en charge par le noyau actuel : .txt et .md (UTF-8)'}
              </span>
            </div>
          </div>

          <div className="flex w-full items-center gap-2 sm:w-auto">
            {selectedFile ? (
              <>
                <Button
                  onClick={() => upload.mutate(selectedFile)}
                  disabled={upload.isPending}
                  className="flex-1 sm:flex-initial"
                >
                  {upload.isPending ? (
                    <>
                      <LoaderCircle size={15} className="animate-spin" />
                      Importation…
                    </>
                  ) : (
                    <>
                      <Check size={15} />
                      Confirmer l’import
                    </>
                  )}
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Annuler la sélection du fichier"
                  onClick={() => setSelectedFile(null)}
                  disabled={upload.isPending}
                >
                  <X size={16} />
                </Button>
              </>
            ) : (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
              >
                Parcourir…
              </Button>
            )}
          </div>
        </div>

        {upload.isError && <ErrorState error={upload.error} className="mt-3" />}
      </section>

      {/* Liste des documents */}
      <section aria-labelledby="library-heading" className="space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2
              id="library-heading"
              className="text-[18px] font-bold tracking-[-0.02em] text-[var(--text-primary)]"
            >
              Bibliothèque documentaire
            </h2>
            <p className="text-[13px] text-[var(--text-secondary)]">
              {docs.isSuccess
                ? `${allDocs.length} document${allDocs.length > 1 ? 's' : ''} disponible${allDocs.length > 1 ? 's' : ''} dans cette session.`
                : 'Sélectionnez un document pour ouvrir son atelier d’analyse et de revue.'}
            </p>
          </div>

          {allDocs.length > 0 && (
            <div className="relative w-full sm:w-64">
              <Search
                size={15}
                className="pointer-events-none absolute inset-inline-start-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)]"
              />
              <label htmlFor="library-filter" className="sr-only">
                Filtrer les documents
              </label>
              <input
                id="library-filter"
                type="search"
                value={filterText}
                onChange={(event) => setFilterText(event.target.value)}
                placeholder="Filtrer par titre ou format…"
                className="h-9.5 w-full rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] ps-9 pe-3 text-[13px] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
              />
            </div>
          )}
        </div>

        {docs.isPending ? (
          <DocumentListSkeleton />
        ) : docs.isError ? (
          <ErrorState error={docs.error} retry={() => void docs.refetch()} />
        ) : allDocs.length === 0 ? (
          <EmptyState
            icon={FolderOpen}
            title="Aucun document dans votre bibliothèque"
            description="Importez un fichier .txt ou .md depuis votre ordinateur, ou chargez la note de cadrage d’exemple pour parcourir immédiatement le cycle complet d’analyse et de validation."
            action={
              <div className="flex flex-wrap justify-center gap-2.5">
                <Button onClick={handleImportSample} disabled={upload.isPending}>
                  <FilePlus2 size={15} />
                  Charger le document d’exemple
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={upload.isPending}
                >
                  <Upload size={15} />
                  Importer un fichier
                </Button>
              </div>
            }
          />
        ) : filteredDocs.length === 0 ? (
          <EmptyState
            compact
            icon={Search}
            title="Aucun document ne correspond à votre recherche"
            description={`Aucun résultat pour « ${filterText} ».`}
            action={
              <Button variant="secondary" size="sm" onClick={() => setFilterText('')}>
                Réinitialiser le filtre
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {filteredDocs.map((doc) => (
              <DocumentCard
                key={doc.doc_id}
                doc={doc}
                onOpen={() => navigate(`/documents/${encodeURIComponent(doc.doc_id)}`)}
                onDelete={() => setDocToDelete(doc)}
              />
            ))}
          </div>
        )}
      </section>

      {/* Rappel de gouvernance sobre */}
      <footer className="flex flex-col gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3.5 text-[12.5px] text-[var(--text-secondary)] sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <ShieldCheck size={16} className="shrink-0 text-[var(--accent-primary)]" />
          <span>
            Les versions originales restent immuables : chaque application crée une
            nouvelle version traçable.
          </span>
        </div>
        <span className="flex items-center gap-1.5 font-medium text-[var(--text-muted)]">
          <BookOpenCheck size={14} />
          Contrôle humain obligatoire
        </span>
      </footer>

      <Dialog
        open={Boolean(docToDelete)}
        onOpenChange={(open) => {
          if (!open && !remove.isPending) setDocToDelete(null)
        }}
        title="Supprimer ce document ?"
        description="Cette action retire le document, ses versions et ses propositions de la session active."
        preventClose={remove.isPending}
      >
        <p className="text-[13.5px] leading-relaxed text-[var(--text-secondary)]">
          Vous êtes sur le point de supprimer{' '}
          <strong className="text-[var(--text-primary)]">
            {docToDelete?.titre || docToDelete?.doc_id}
          </strong>{' '}
          (version courante {docToDelete?.version_courante}).
        </p>
        <div className="mt-5 flex justify-end gap-2.5">
          <Button
            variant="secondary"
            onClick={() => setDocToDelete(null)}
            disabled={remove.isPending}
          >
            Annuler
          </Button>
          <Button
            variant="danger"
            onClick={() => docToDelete && remove.mutate(docToDelete.doc_id)}
            disabled={remove.isPending}
          >
            {remove.isPending ? (
              <>
                <LoaderCircle size={15} className="animate-spin" />
                Suppression…
              </>
            ) : (
              <>
                <Trash2 size={15} />
                Supprimer
              </>
            )}
          </Button>
        </div>
      </Dialog>
    </div>
  )
}

function DocumentCard({
  doc,
  onOpen,
  onDelete,
}: {
  doc: Document
  onOpen: () => void
  onDelete: () => void
}) {
  return (
    <article className="group flex flex-col justify-between rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-5 shadow-[var(--shadow-xs)] transition-all duration-[150ms] hover:border-[var(--accent-primary)] hover:shadow-[var(--shadow-sm)]">
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className="grid h-9.5 w-9.5 place-items-center rounded-lg bg-[var(--accent-primary-soft)] text-[var(--accent-primary)]">
            <FileText size={18} />
          </div>
          <div className="flex items-center gap-1.5">
            <Badge tone="neutral">{doc.format_origine.toUpperCase()}</Badge>
            <Badge tone="primary">v{doc.version_courante}</Badge>
          </div>
        </div>

        <h3 className="mt-4 text-[15.5px] font-semibold leading-snug tracking-[-0.015em] text-[var(--text-primary)]">
          <button
            type="button"
            onClick={onOpen}
            className="text-start hover:text-[var(--accent-primary)] focus-visible:underline"
          >
            {doc.titre || 'Document sans titre'}
          </button>
        </h3>

        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[var(--text-muted)]">
          <span>Importé le {formatDate(doc.cree_le)}</span>
          {doc.langue && <span>· {doc.langue.toUpperCase()}</span>}
        </div>

        {doc.avertissements.length > 0 && (
          <div className="mt-3 flex items-center gap-1.5 rounded-lg border border-[var(--status-pending-border)] bg-[var(--status-pending-bg)] px-2.5 py-1.5 text-[11.5px] text-[var(--status-pending)]">
            <AlertTriangle size={13} className="shrink-0" />
            <span>
              {doc.avertissements.length} avertissement
              {doc.avertissements.length > 1 ? 's' : ''} d’import
            </span>
          </div>
        )}
      </div>

      <div className="mt-5 flex items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-3.5">
        <Button variant="ghost" size="sm" onClick={onOpen} className="-ms-2 text-[var(--accent-primary)]">
          Ouvrir l’atelier
          <ArrowRight size={14} />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Supprimer ${doc.titre || doc.doc_id}`}
          onClick={onDelete}
          className="text-[var(--text-muted)] hover:text-[var(--status-rejected)]"
        >
          <Trash2 size={15} />
        </Button>
      </div>
    </article>
  )
}

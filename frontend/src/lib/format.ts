import type { BadgeTone } from '../design-system/Badge'

export function formatDate(value: string): string {
  try {
    return new Intl.DateTimeFormat('fr-FR', {
      dateStyle: 'medium',
    }).format(new Date(value))
  } catch {
    return value
  }
}

export function formatDateTime(value: string): string {
  try {
    return new Intl.DateTimeFormat('fr-FR', {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(value))
  } catch {
    return value
  }
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} o`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Ko`
  return `${(bytes / (1024 * 1024)).toFixed(2)} Mo`
}

export function labelEtatProposition(etat: string): string {
  const labels: Record<string, string> = {
    en_attente: 'En attente',
    acceptee: 'Acceptée',
    refusee: 'Refusée',
    obsolete: 'Obsolète',
    appliquee: 'Appliquée',
    ecartee_par_verification: 'Écartée (vérification)',
  }
  return labels[etat] ?? etat.replaceAll('_', ' ')
}

export function toneEtatProposition(etat: string): BadgeTone {
  switch (etat) {
    case 'en_attente':
      return 'pending'
    case 'acceptee':
      return 'accepted'
    case 'refusee':
      return 'rejected'
    case 'appliquee':
      return 'primary'
    default:
      return 'neutral'
  }
}

export function labelGravite(gravite: string): string {
  const labels: Record<string, string> = {
    information: 'Information',
    mineure: 'Mineure',
    majeure: 'Majeure',
    critique: 'Critique',
  }
  return labels[gravite] ?? gravite
}

export function toneGravite(gravite: string): BadgeTone {
  switch (gravite) {
    case 'critique':
      return 'rejected'
    case 'majeure':
      return 'pending'
    case 'mineure':
      return 'primary'
    default:
      return 'neutral'
  }
}

export function labelCategorie(categorie: string): string {
  const labels: Record<string, string> = {
    structure: 'Structure',
    redaction: 'Rédaction',
    style: 'Style',
    coherence_date: 'Cohérence des dates',
    coherence_chiffre: 'Cohérence chiffrée',
    terminologie: 'Terminologie',
    logique: 'Logique',
    repetition: 'Répétition',
    hors_sujet: 'Hors sujet',
  }
  return labels[categorie] ?? categorie.replaceAll('_', ' ')
}

export function labelModeTraitement(mode: string): string {
  if (mode === 'complet') return 'Complet (LLM)'
  if (mode === 'heuristique') return 'Heuristique (sans LLM)'
  return mode
}

export function labelEtatAnalyse(etat: string): string {
  const labels: Record<string, string> = {
    en_attente: 'En attente',
    en_cours: 'En cours',
    terminee: 'Terminée',
    terminee_avec_erreurs_partielles: 'Terminée (partielle)',
    annulee: 'Annulée',
    echouee: 'Échouée',
  }
  return labels[etat] ?? etat.replaceAll('_', ' ')
}

export function labelTypeConflit(type: string): string {
  const labels: Record<string, string> = {
    recouvrement_textuel: 'Chevauchement textuel',
    conflit_structurel: 'Conflit structurel',
    doublon: 'Doublon détecté',
  }
  return labels[type] ?? type.replaceAll('_', ' ')
}

export function labelConfiance(niveau: string): string {
  const labels: Record<string, string> = {
    faible: 'Vérification faible',
    moyenne: 'Vérification moyenne',
    elevee: 'Vérification élevée',
  }
  return labels[niveau] ?? niveau
}

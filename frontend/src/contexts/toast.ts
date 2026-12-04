import { createContext, useContext } from 'react'

export type ToastTone = 'info' | 'success' | 'warning' | 'error'

export type ToastItem = {
  id: string
  tone: ToastTone
  title: string
  description?: string
}

export type ToastContextValue = {
  notify: (toast: Omit<ToastItem, 'id'>) => void
}

export const ToastContext = createContext<ToastContextValue | null>(null)

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext)
  if (!ctx) {
    throw new Error('useToast doit être utilisé dans un ToastProvider.')
  }
  return ctx
}

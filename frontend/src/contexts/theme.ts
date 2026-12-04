import { createContext, useContext } from 'react'

export type Theme = 'light' | 'dark' | 'system'
export type ReaderFont = 'editorial' | 'sans'

export type ThemeContextValue = {
  theme: Theme
  setTheme: (theme: Theme) => void
  readerFont: ReaderFont
  setReaderFont: (font: ReaderFont) => void
}

export const ThemeContext = createContext<ThemeContextValue | null>(null)

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error('useTheme doit être utilisé dans un ThemeProvider.')
  }
  return ctx
}

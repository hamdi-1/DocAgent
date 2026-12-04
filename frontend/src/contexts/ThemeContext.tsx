import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { ThemeContext, type ReaderFont, type Theme } from './theme'

const THEME_KEY = 'docagent-theme'
const FONT_KEY = 'docagent-reader-font'

function readInitialTheme(): Theme {
  try {
    const saved = localStorage.getItem(THEME_KEY)
    if (saved === 'light' || saved === 'dark' || saved === 'system') return saved
  } catch {
    // Stockage local indisponible
  }
  return 'system'
}

function readInitialFont(): ReaderFont {
  try {
    const saved = localStorage.getItem(FONT_KEY)
    if (saved === 'editorial' || saved === 'sans') return saved
  } catch {
    // Stockage local indisponible
  }
  return 'editorial'
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(readInitialTheme)
  const [readerFont, setReaderFont] = useState<ReaderFont>(readInitialFont)

  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => {
      const isDark = theme === 'dark' || (theme === 'system' && media.matches)
      document.documentElement.classList.toggle('dark', isDark)
    }
    apply()
    try {
      localStorage.setItem(THEME_KEY, theme)
    } catch {
      // Ignorer si le navigateur bloque localStorage
    }
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [theme])

  useEffect(() => {
    try {
      localStorage.setItem(FONT_KEY, readerFont)
    } catch {
      // Ignorer si le navigateur bloque localStorage
    }
  }, [readerFont])

  const value = useMemo(
    () => ({ theme, setTheme, readerFont, setReaderFont }),
    [theme, readerFont],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

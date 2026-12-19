import { useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback, type ReactNode } from 'react'

import { parseOpening, openingText, type Opening } from './opening'
import { ReportOpener } from './opener'
import { PathogenReportDialog } from './PathogenReportDialog'

/**
 * Holds the Pathogen Report for every page. The open report is the root
 * search parameter `report` (report/opening.ts), beside `sample`, so a
 * reload keeps it open; a text that names no opening opens nothing and asks
 * for nothing. Opening writes the parameter, closing removes it and keeps
 * every other one.
 */
export function ReportHost({ children }: { children?: ReactNode }) {
  const search = useSearch({ from: '__root__' })
  const navigate = useNavigate()
  const opening = parseOpening(search.report)
  const sample = typeof search.sample === 'string' ? search.sample : undefined
  const open = useCallback((o: Opening) => {
    void navigate({ to: '.', search: (prev) => ({ ...prev, report: openingText(o) }) })
  }, [navigate])
  const close = useCallback(() => {
    // Replace, so that Back after a close does not open the report again.
    void navigate({ to: '.', search: (prev) => ({ ...prev, report: undefined }), replace: true })
  }, [navigate])
  return (
    <ReportOpener.Provider value={open}>
      {children}
      <PathogenReportDialog opening={opening} sample={sample} onClose={close} />
    </ReportOpener.Provider>
  )
}

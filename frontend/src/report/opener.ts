import { createContext, useContext } from 'react'

import type { Opening } from './opening'

/** Provided by ReportHost: the function that opens the Pathogen Report. */
export const ReportOpener = createContext<((opening: Opening) => void) | null>(null)

/**
 * The function that opens the Pathogen Report, or null outside a ReportHost
 * (a component shown alone, as in the catalogue): a card then shows no
 * report control.
 */
export function useReportOpener(): ((opening: Opening) => void) | null {
  return useContext(ReportOpener)
}

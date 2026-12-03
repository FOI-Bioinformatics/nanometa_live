// The export the Dashboard's Export Results dialog follows, held for the
// whole page (ExportFollowProvider, mounted in the shell) so that leaving the
// Dashboard and coming back keeps it. Kept apart from the provider so that
// the provider's file exports a component only.

import { createContext, useContext } from 'react'

/**
 * The export the dialog follows: its id and its job's. `shown` is set once
 * the dialog has stated the export's end; an ended export is let go only
 * after that, when the dialog is opened again (or another export starts),
 * so an outcome that arrived while the dialog was closed is never lost
 * unseen (final review of plan 4c, F-I1).
 */
export type Followed = { exportId: string; jobId: string; shown: boolean }

export interface ExportFollow {
  followed: Followed | null
  /** Follow an export (a 202, or the running export the server names). */
  follow(exportId: string, jobId: string): void
  /** The dialog stated the export's end. */
  markShown(exportId: string): void
  /** Let go of the followed export; it is not followed again from the defaults. */
  dismiss(): void
  /** Whether this page let go of the export `exportId`. */
  dismissed(exportId: string): boolean
}

export const ExportFollowContext = createContext<ExportFollow | null>(null)

/** The page's export follow, or null outside an ExportFollowProvider. */
export function useExportFollowContext(): ExportFollow | null {
  return useContext(ExportFollowContext)
}

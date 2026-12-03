import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'

import { ExportFollowContext, type ExportFollow, type Followed } from './exportContext'

/**
 * Holds the export the Export Results dialog follows for every page, as the
 * run control's state is held (RunControlProvider): a navigation away from
 * the Dashboard unmounts the dialog, not the export it follows. A reload
 * starts empty; the dialog then finds a running export in GET
 * /exports/defaults (`running`).
 */
export function ExportFollowProvider({ children }: { children: ReactNode }) {
  const [followed, setFollowed] = useState<Followed | null>(null)
  const letGo = useRef(new Set<string>())

  const follow = useCallback((exportId: string, jobId: string) => {
    letGo.current.delete(exportId)
    setFollowed({ exportId, jobId, shown: false })
  }, [])
  const markShown = useCallback((exportId: string) => {
    setFollowed((current) => (current !== null && current.exportId === exportId && !current.shown
      ? { ...current, shown: true }
      : current))
  }, [])
  const dismiss = useCallback(() => {
    setFollowed((current) => {
      if (current !== null) letGo.current.add(current.exportId)
      return null
    })
  }, [])
  const dismissed = useCallback((exportId: string) => letGo.current.has(exportId), [])

  const value = useMemo<ExportFollow>(
    () => ({ followed, follow, markShown, dismiss, dismissed }),
    [followed, follow, markShown, dismiss, dismissed],
  )
  return <ExportFollowContext.Provider value={value}>{children}</ExportFollowContext.Provider>
}

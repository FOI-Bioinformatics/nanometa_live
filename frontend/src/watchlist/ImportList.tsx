import { Button } from '@mantine/core'
import { IconUpload } from '@tabler/icons-react'
import { useState, type ChangeEvent } from 'react'

import { api, type WatchlistJobRefusal } from '../api/client'
import type { WatchlistJob } from './jobs'
import { JobRegions, NoticeBox } from './notices'
import { OWN_WORDS, WORDS } from './words'

/** A file whose name is already one of the operator's files: the server's title, and the file to send again. */
interface ReplaceOffer { file: File; title: string }

/**
 * Import YAML Watchlist: the chosen .yaml or .yml file is sent as the
 * request's body under its own name (POST /watchlist/imports) and the import
 * is followed as a job: its progress, then its outcome, which names the
 * entries without a taxonomy ID. A name that is already one of the
 * operator's files is answered with the replace offer (Dash's "Replace
 * existing" or Cancel); Replace sends the same file again with
 * `replace=true`. The server's sentence for that answer names the folder,
 * which this page does not show, so the offer is worded here. Every other
 * refusal (too large, a built-in list's name, an unusable name) is the
 * server's title and sentence.
 */
export function ImportList({ follow }: { follow: WatchlistJob }) {
  const [offer, setOffer] = useState<ReplaceOffer | null>(null)
  const busy = follow.pending !== null || follow.running

  const send = async (file: File, replace: boolean) => {
    setOffer(null)
    follow.clear()
    const answer = await follow.start(() => api.watchlistImport(file, file.name, replace))
    if (answer?.status === 409 && (answer.body as WatchlistJobRefusal).code === 'exists') {
      follow.dismiss()
      setOffer({ file, title: (answer.body as WatchlistJobRefusal).title })
    }
  }

  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.currentTarget.files?.[0]
    // The same file can be chosen again after a refusal.
    e.currentTarget.value = ''
    if (file !== undefined) void send(file, false)
  }

  const offerBox = offer === null ? null : (
    <NoticeBox level="warning" title={offer.title} text={OWN_WORDS.existsSentence(offer.file.name)} onDismiss={() => setOffer(null)}>
      <div className="nm-wl-actions">
        <Button size="xs" disabled={busy} onClick={() => void send(offer.file, true)}>{WORDS.replaceExisting}</Button>
        <Button size="xs" variant="default" disabled={busy} onClick={() => setOffer(null)}>{WORDS.cancel}</Button>
      </div>
    </NoticeBox>
  )

  return (
    <div className="nm-wl-import">
      <label className="nm-wl-upload" data-disabled={busy || undefined}>
        <IconUpload size={14} aria-hidden="true" />
        <span>{WORDS.importYaml}</span>
        <input type="file" accept=".yaml,.yml" className="nm-wl-file-input" disabled={busy} onChange={choose} />
      </label>
      <JobRegions follow={follow} label={OWN_WORDS.importNotices} offer={offerBox} />
    </div>
  )
}

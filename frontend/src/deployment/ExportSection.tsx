// The Export section of the Deployment page (Dash's Export Bundle card):
// the folder and file name (from the defaults, the folder browser or typed),
// the engine with its platform note, pre-warm for conda only, the image
// platform for Docker and Apptainer only, the estimated size for the options,
// and Export, which starts a cancellable job. The page decides only which
// request to send; every label of an engine, platform note, estimate,
// refusal and outcome is the server's.

import { Button, Checkbox, NativeSelect, Radio, TextInput } from '@mantine/core'
import { IconFolderOpen } from '@tabler/icons-react'
import { useEffect, useId, useRef, useState } from 'react'

import {
  api, type DeploymentEngine, type DeploymentEngineView, type DeploymentExportRequest, type DeploymentRefusal,
  type DeploymentResponse,
} from '../api/client'
import { useDeploymentDefaults, useDeploymentEstimate } from '../api/queries'
import { FolderDialog } from '../components/FolderDialog'
import { errorText } from '../watchlist/jobs'
import { ExportRegions } from './ExportOutcome'
import type { DeploymentJob } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

/** The engine's platform note: its lead in bold when the sentence starts with it. */
function PlatformNote({ engine }: { engine: DeploymentEngineView }) {
  const lead = engine.platform_lead
  const leads = lead !== '' && engine.platform_sentence.startsWith(lead)
  return (
    <p role="note" className="nm-dep-note">
      {leads ? <><strong>{lead.trim()}</strong> {engine.platform_sentence.slice(lead.length)}</> : engine.platform_sentence}
    </p>
  )
}

/** The folder and file name start from the defaults, once they are read; a typed value is kept. */
function useDefaults() {
  const defaults = useDeploymentDefaults()
  const [folder, setFolder] = useState('')
  const [filename, setFilename] = useState('')
  const filled = useRef(false)
  useEffect(() => {
    if (filled.current || defaults.data === undefined) return
    filled.current = true
    setFolder(defaults.data.folder)
    setFilename(defaults.data.filename)
  }, [defaults.data])
  const problem = defaults.isError ? errorText(defaults.error, OWN_WORDS.defaultsError) : null
  return { folder, setFolder, filename, setFilename, problem }
}

export function ExportSection({ view, exportJob }: { view: DeploymentResponse; exportJob: DeploymentJob }) {
  const heading = useId()
  const { folder, setFolder, filename, setFilename, problem } = useDefaults()
  const [engine, setEngine] = useState<DeploymentEngine>('conda')
  const [preWarm, setPreWarm] = useState(false)
  const [platform, setPlatform] = useState<string | null>(view.target_platforms[0]?.value ?? null)
  const [replace, setReplace] = useState(false)
  const [browsing, setBrowsing] = useState(false)
  // The request an exists refusal answered, offered again with replace set.
  const [offer, setOffer] = useState<DeploymentExportRequest | null>(null)
  // The request whose readiness warnings a confirmation lists.
  const sent = useRef<DeploymentExportRequest | null>(null)
  const chosen = view.engines.find((e) => e.engine === engine) ?? view.engines[0]
  const preWarmSent = chosen?.pre_warm_applies === true && preWarm
  const estimate = useDeploymentEstimate(engine, preWarmSent)
  const busy = exportJob.running || exportJob.pending !== null

  const send = async (request: DeploymentExportRequest) => {
    setOffer(null)
    exportJob.clear()
    sent.current = request
    const answer = await exportJob.start(() => api.deploymentExport(request))
    if (answer?.status === 409 && (answer.body as DeploymentRefusal).code === 'exists') setOffer(request)
  }
  const request = (): DeploymentExportRequest => ({
    folder: folder.trim(), filename: filename.trim(), engine, pre_warm: preWarmSent,
    target_platform: chosen?.target_platform_applies === true ? platform : null, replace, accept_warnings: null,
  })
  // A confirmation of a job taken up from GET /jobs (another tab, a reload)
  // confirms the options the form holds.
  const confirm = (names: string[]) => void send({ ...(sent.current ?? request()), accept_warnings: names })

  return (
    <section className="nm-dep-section" aria-labelledby={heading}>
      <h2 id={heading} className="nm-dep-heading">{WORDS.exportTitle}</h2>
      <p className="nm-dep-help">{WORDS.exportHelp}</p>
      {view.export_during_run !== null && <p className="nm-dep-line">{view.export_during_run}</p>}
      <div className="nm-dep-path-row">
        <TextInput className="nm-dep-path-input" size="xs" label={WORDS.saveTo} placeholder={WORDS.folderPlaceholder}
          value={folder} onChange={(e) => setFolder(e.currentTarget.value)} />
        <Button size="xs" variant="default" aria-label={WORDS.browseFolder} title={WORDS.browseFolder}
          onClick={() => setBrowsing(true)}>
          <IconFolderOpen size={16} aria-hidden="true" />
        </Button>
      </div>
      {problem !== null && <p className="nm-dep-help">{problem}</p>}
      <TextInput size="xs" label={WORDS.filename} value={filename} onChange={(e) => setFilename(e.currentTarget.value)} />
      <Checkbox size="xs" label={WORDS.replace} checked={replace} onChange={(e) => setReplace(e.currentTarget.checked)} />
      <Radio.Group label={WORDS.containerization} value={engine}
        onChange={(value) => setEngine(value as DeploymentEngine)}>
        <div className="nm-dep-engines">
          {view.engines.map((e) => (
            <Radio key={e.engine} size="xs" value={e.engine} label={e.label} disabled={!e.available} />
          ))}
        </div>
      </Radio.Group>
      {chosen?.pre_warm_applies === true && (
        <Checkbox size="xs" label={WORDS.preWarm} checked={preWarm} onChange={(e) => setPreWarm(e.currentTarget.checked)} />
      )}
      {chosen?.target_platform_applies === true && (
        <NativeSelect size="xs" label={WORDS.targetPlatform} value={platform ?? ''}
          data={view.target_platforms.map((p) => ({ value: p.value, label: p.label }))}
          onChange={(e) => setPlatform(e.currentTarget.value)} />
      )}
      {chosen !== undefined && <PlatformNote engine={chosen} />}
      {estimate.data !== undefined && (
        <p className="nm-dep-line">{estimate.data.text}</p>
      )}
      <div>
        <Button size="xs" disabled={busy || folder.trim() === '' || filename.trim() === ''} onClick={() => void send(request())}>
          {WORDS.exportTitle}
        </Button>
      </div>
      <p className="nm-dep-help">{WORDS.exportNote}</p>
      <ExportRegions follow={exportJob} offer={offer !== null}
        onReplace={() => { if (offer !== null) void send({ ...offer, replace: true }) }}
        onConfirm={confirm} />
      {browsing && (
        <FolderDialog start={folder.trim() === '' ? undefined : folder.trim()}
          onSelect={(path) => { setFolder(path); setBrowsing(false) }}
          onClose={() => setBrowsing(false)} />
      )}
    </section>
  )
}

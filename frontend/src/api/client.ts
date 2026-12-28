// Typed client for the read-only API under /api/v1. It does not retry:
// TanStack Query decides when a failed request is repeated.

import type { components } from './schema'

type Schemas = components['schemas']
export type RunStatusResponse = Schemas['RunStatusResponse']
export type VerdictResponse = Schemas['VerdictResponse']
export type SamplesResponse = Schemas['SamplesResponse']
export type AlertsResponse = Schemas['AlertsResponse']
export type AlertSamplesResponse = Schemas['AlertSamplesResponse']
export type ReadinessResponse = Schemas['ReadinessResponse']
export type OrganismsResponse = Schemas['OrganismsResponse']
export type DashboardResponse = Schemas['DashboardResponse']
export type SampleTableResponse = Schemas['SampleTableResponse']
export type NoticesResponse = Schemas['NoticesResponse']
export type PathogenReportResponse = Schemas['PathogenReportResponse']
export type ReportsResponse = Schemas['ReportsResponse']
export type QcResponse = Schemas['QcResponse']
export type QcTableResponse = Schemas['QcTableResponse']
export type QcChartsResponse = Schemas['QcChartsResponse']
export type TaxonomyResponse = Schemas['TaxonomyResponse']
export type ValidationResponse = Schemas['ValidationResponse']
export type ValidationReadsResponse = Schemas['ValidationReadsResponse']
export type ValidationCoverageResponse = Schemas['ValidationCoverageResponse']
export type ValidationCoverageDetailResponse = Schemas['ValidationCoverageDetailResponse']
export type ValidationConsensusResponse = Schemas['ValidationConsensusResponse']
export type Health = Schemas['Health']
export type RunStartResponse = Schemas['RunStartResponse']
export type RunStopResponse = Schemas['RunStopResponse']
export type CollisionView = Schemas['CollisionView']
export type RefusalView = Schemas['RefusalView']
export type AckStateView = Schemas['AckStateView']
export type AckChanged = Schemas['AckChanged']
export type AckRefusal = Schemas['AckRefusal']
/** What POST /alerts/acknowledge takes: the results folder, the entry and the reads of one answer, as received. */
export interface AcknowledgeRequest {
  results_dir: string
  entry: Schemas['EntryRef']
  reads: number
}
export type JobView = Schemas['JobView']
export type JobsResponse = Schemas['JobsResponse']
export type WriteRefusalView = Schemas['WriteRefusalView']
export type ConfigurationResponse = Schemas['ConfigurationResponse']
export type ConfigurationViewModel = Schemas['ConfigurationViewModel']
export type ConfigGroupView = Schemas['ConfigGroupView']
export type ConfigFieldView = Schemas['ConfigFieldView']
export type ConfigNoticeView = Schemas['ConfigNoticeView']
export type ConfigRefusalView = Schemas['ConfigRefusalView']
export type ConfigPathCheckResponse = Schemas['ConfigPathCheckResponse']
export type ConfigFoldersResponse = Schemas['ConfigFoldersResponse']
export type ConfigPresetsResponse = Schemas['ConfigPresetsResponse']
export type ConfigPresetView = Schemas['ConfigPresetView']
export type ExportDefaults = Schemas['ExportDefaults']
export type ExportStarted = Schemas['ExportStarted']
export type ExportRefusal = Schemas['ExportRefusal']
export type ExportStatus = Schemas['ExportStatus']
export type JobCancelRefusal = Schemas['JobCancelRefusal']
export type WatchlistResponse = Schemas['WatchlistResponse']
export type WatchlistEntryView = Schemas['WatchlistEntryView']
export type WatchlistListView = Schemas['WatchlistListView']
export type WatchlistChanged = Schemas['WatchlistChanged']
export type WatchlistRefusal = Schemas['WatchlistRefusal']
export type WatchlistJobStarted = Schemas['WatchlistJobStarted']
export type WatchlistJobRefusal = Schemas['WatchlistJobRefusal']
/** The answer of a watchlist job route: 202 with the job, or 409 with why none was started. */
export type WatchlistJobAnswer = WriteAnswer<WatchlistJobStarted | WatchlistJobRefusal>
export type WatchlistListEntriesResponse = Schemas['WatchlistListEntriesResponse']
export type WatchlistLookupResponse = Schemas['WatchlistLookupResponse']
export type WatchlistLookupRecord = Schemas['WatchlistLookupRecord']
export type LookupResult = Schemas['LookupResult']
export type WatchlistVerificationView = Schemas['WatchlistVerificationView']
export type PreparationResponse = Schemas['PreparationResponse']
export type PrepStageView = Schemas['PrepStageView']
export type PrepDatabaseView = Schemas['PrepDatabaseView']
export type PreparationRefusal = Schemas['PreparationRefusal']
export type PrepJobStarted = Schemas['PrepJobStarted']
export type PrepChanged = Schemas['PrepChanged']
/** A stage of the Prepare sequence, or all of them (Run All). */
export type PrepRunStage = PrepStageView['stage'] | 'all'
/** The answer of a Preparation route that starts a job: 202 with the job, or 409 with why none was started. */
export type PrepJobAnswer = WriteAnswer<PrepJobStarted | PreparationRefusal>
/** The answer of a Preparation write: 200 (202 for Check Everything) with the change, or 409 with the refusal. */
export type PrepWriteAnswer = WriteAnswer<PrepChanged | PreparationRefusal>
export type PrepGenomesView = Schemas['PrepGenomesView']
export type PrepGenomeRowView = Schemas['PrepGenomeRowView']
export type PrepDeleteAllView = Schemas['PrepDeleteAllView']
export type PrepUnrecognisedResponse = Schemas['PrepUnrecognisedResponse']
export type DeploymentResponse = Schemas['DeploymentResponse']
export type DeploymentEngineView = Schemas['DeploymentEngineView']
export type DeploymentDefaultsResponse = Schemas['DeploymentDefaultsResponse']
export type DeploymentEstimateResponse = Schemas['DeploymentEstimateResponse']
export type DeploymentRefusal = Schemas['DeploymentRefusal']
export type DeploymentJobStarted = Schemas['DeploymentJobStarted']
export type DeploymentDetail = Schemas['DeploymentDetail']
export type DeploymentStageLink = Schemas['DeploymentStageLink']
export type OnDemandView = Schemas['OnDemandView']
export type OnDemandJobStarted = Schemas['OnDemandJobStarted']
export type OnDemandRefusal = Schemas['OnDemandRefusal']
export type OnDemandResult = Schemas['OnDemandResult']
/** The answer of POST /organisms/{taxid}/validate: 202 with the job, or 409 with why none was started. */
export type OnDemandJobAnswer = WriteAnswer<OnDemandJobStarted | OnDemandRefusal>
/** What it sends: the sample in view (null: all samples) and the method; a watched card names its entry too (R20). */
export interface OnDemandRequest {
  sample: string | null
  method: OnDemandResult['method']
  entry_id?: string
}
/** A containerization engine of a bundle. */
export type DeploymentEngine = DeploymentEngineView['engine']
/** The answer of a Deployment route that starts a job: 202 with the job, or 409 with why none was started. */
export type DeploymentJobAnswer = WriteAnswer<DeploymentJobStarted | DeploymentRefusal>
/** What POST /deployment/export sends: the options of the export form. */
export interface DeploymentExportRequest {
  folder: string
  filename: string
  engine: DeploymentEngine
  pre_warm: boolean
  target_platform: string | null
  replace: boolean
  /** The names of the readiness warnings the operator confirmed (null: none shown yet). */
  accept_warnings: string[] | null
}
/** What POST /deployment/verify sends: the bundle file and, optionally, the Kraken2 database folder. */
export interface DeploymentVerifyRequest {
  bundle: string
  kraken_db: string | null
}
/** What POST /deployment/import sends: the bundle file, the Kraken2 database folder and Force. */
export interface DeploymentImportRequest {
  bundle: string
  kraken_db: string
  force: boolean
}
/** Where a genome import reads from: a folder, or an archive file. */
export type PrepImportKind = 'folder' | 'archive'
/** A file of the last import given a taxid; a text that is not a whole number is sent as typed, for the server to refuse. */
export interface PrepMappedFile { name: string; taxid: number | string }
/**
 * What the folder browser lists: folders; or folders and the archives a
 * genome import reads (archive); or folders and the bundles an import or a
 * verification reads, .tar.gz and .tgz (bundle).
 */
export type FolderMode = 'folder' | 'archive' | 'bundle'
/** The databases Verify and Look up ask. */
export type WatchlistDatabase = 'ncbi' | 'gtdb'
/** What Add custom species sends (POST /watchlist/custom); a number the form could not read is sent as typed. */
export interface WatchlistCustomSpecies {
  name: string
  taxid: number | string | null
  db_taxid: number | string | null
  threat_level: string
  alert_threshold: number | string
  organism_type: string | null
  annotation: string
  lookup?: WatchlistLookupRecord | null
}
/** The answer of a watchlist write: 200 with the change, or 409 with the refusal. */
export type WatchlistWriteAnswer = WriteAnswer<WatchlistChanged | WatchlistRefusal>
/**
 * The values the edit dialog sends for an entry (and the values it opened
 * with): the fields of `editable_fields`, as the watchlist service takes them.
 */
export type WatchlistEntryValues = Record<string, string | number | boolean | null>
/** A value Apply sends for one field: a text, a switch's state, or a multiple choice's texts. */
export type ConfigValue = string | boolean | string[]
/** A collision decision; a first press sends none. */
export type StartDecision = 'archive' | 'continue'

/**
 * The Taxonomy page's settings, in the order of the server's query parameters
 * (SETTING_PARAMS in nanometa_live/api/taxonomy.py).
 */
export const TAXONOMY_PARAMS = ['view', 'preset', 'levels', 'domains', 'min_reads', 'max_taxa', 'color', 'height'] as const
export type TaxonomyParam = (typeof TAXONOMY_PARAMS)[number]
/** The settings as the URL holds them: literal text, a list of texts when a parameter is repeated. */
export type TaxonomySettingsText = Partial<Record<TaxonomyParam, string | string[]>>

/**
 * The query string of the settings, '' when none is set: each parameter as
 * the URL holds it, in a fixed order, repeated as it is repeated there. The
 * server normalises the values and states what it applied.
 */
export function taxonomyQuery(settings: TaxonomySettingsText): string {
  const params = new URLSearchParams()
  for (const name of TAXONOMY_PARAMS) {
    const value = settings[name]
    if (value === undefined) continue
    for (const v of Array.isArray(value) ? value : [value]) params.append(name, v)
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

type AppliedTaxonomySettings = Schemas['TaxonomySettingsView']

/**
 * The standalone chart file (GET .../taxonomy/export.html) of the settings a
 * response applied (C6): the server answered with these values, so the file
 * is of the chart shown, whatever the URL holds. The levels are sent under
 * every preset; under a named preset the server takes the preset's own.
 */
export function taxonomyExportUrl(sample: string | null, s: AppliedTaxonomySettings): string {
  const route = sample === null ? '/taxonomy/export.html' : `/samples/${encodeURIComponent(sample)}/taxonomy/export.html`
  return `${API_BASE}${route}${taxonomyQuery({
    view: s.view,
    preset: s.preset,
    levels: [...s.levels],
    domains: [...s.domains],
    min_reads: String(s.min_reads),
    max_taxa: String(s.max_taxa),
    color: s.color,
    height: s.height,
  })}`
}

/**
 * The Validation page's view settings, in the order of the server's query
 * parameters (VIEW_PARAMS in nanometa_live/api/validation.py). The card
 * filter and sort are the page's own and are not sent.
 */
export const VALIDATION_PARAMS = ['view', 'batch'] as const
export type ValidationParam = (typeof VALIDATION_PARAMS)[number]
export type ValidationSettingsText = Partial<Record<ValidationParam, string>>

/**
 * The query string of the view settings, '' when none is set, in a fixed
 * order. The server normalises the values and states what it applied.
 */
export function validationQuery(settings: ValidationSettingsText): string {
  const params = new URLSearchParams()
  for (const name of VALIDATION_PARAMS) {
    const value = settings[name]
    if (value !== undefined) params.append(name, value)
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** The Watchlist page's settings as the URL holds them: the search and the page, as text. */
export type WatchlistSearchText = { q?: string; page?: string }

/**
 * The query string of the Watchlist page's settings, '' when none is set, in
 * a fixed order. The server normalises them and states what it applied.
 */
export function watchlistQuery(search: WatchlistSearchText): string {
  return queryOf({ q: search.q, page: search.page })
}

/**
 * The Preparation page's genome list as the URL holds it: which list
 * (`genomes`: missing or present) and its page (`genome_page`), as text.
 * Named apart from the Watchlist page's `page`, which the navigation carries.
 */
export type PreparationSearchText = { genomes?: string; genome_page?: string }

/** The query string of GET /preparation for the URL's list and page, '' when none is set. */
export function preparationQuery(search: PreparationSearchText): string {
  return queryOf({ show: search.genomes, page: search.genome_page })
}

/** The server answered, with a status outside 200-299. */
export class ApiError extends Error {
  readonly status: number
  /** The `detail` sentence of a JSON error body (FastAPI's), or null when there is none. */
  readonly detail: string | null
  /**
   * False when the body says that reloading the page cannot help (the write
   * guard's `reload`, WriteRefusalView); true otherwise.
   */
  readonly reload: boolean

  constructor(status: number, message: string, detail: string | null = null, reload = true) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.reload = reload
  }
}

export const API_BASE = '/api/v1'

/** The switched-on entries as a v2.0 watchlist file (Download as YAML), as an attachment. */
export const WATCHLIST_DOWNLOAD_URL = `${API_BASE}/watchlist/download.yaml`

/** The download of an export's report.html (served to this machine only, as an attachment). */
export function exportReportUrl(id: string): string {
  return `${API_BASE}/exports/${encodeURIComponent(id)}/report.html`
}

/** The route of each control that opens the Pathogen Report (report/opening.ts). */
const REPORT_ROUTES = { alert: '/alerts', organism: '/organisms', watched: '/watched' } as const
export type ReportRoute = keyof typeof REPORT_ROUTES

async function errorBody(response: Response): Promise<{ detail: string | null; reload: boolean }> {
  try {
    const body = (await response.json()) as { detail?: unknown; reload?: unknown } | null
    return { detail: typeof body?.detail === 'string' ? body.detail : null, reload: body?.reload !== false }
  } catch {
    return { detail: null, reload: true }
  }
}

async function apiError(response: Response, message: string): Promise<ApiError> {
  const { detail, reload } = await errorBody(response)
  return new ApiError(response.status, message, detail, reload)
}

/** How long a write waits for its answer before it is abandoned as failed. */
export const WRITE_TIMEOUT_MS = 30_000
/**
 * How long a read waits for its whole answer before it is abandoned as
 * failed. Without a limit, a read on a connection that died silently stays in
 * flight, is never sent again, and what it would replace is not marked.
 */
export const READ_TIMEOUT_MS = 30_000

/**
 * A signal that aborts after `ms` with a TimeoutError, or with `outer`'s
 * reason when that aborts first, and the function that ends the wait once
 * the answer was read. A timer of the page,
 * not AbortSignal.timeout, so that it runs on the page's clock.
 */
function timeoutSignal(ms: number, what: 'read' | 'write', outer?: AbortSignal): { signal: AbortSignal; clear: () => void } {
  const controller = new AbortController()
  const timer = setTimeout(() => {
    controller.abort(new DOMException(`The ${what} was not answered in time.`, 'TimeoutError'))
  }, ms)
  const abort = () => {
    clearTimeout(timer)
    controller.abort(outer?.reason)
  }
  if (outer?.aborted) abort()
  outer?.addEventListener('abort', abort)
  return {
    signal: controller.signal,
    clear: () => {
      clearTimeout(timer)
      outer?.removeEventListener('abort', abort)
    },
  }
}

// A network failure rejects with the error fetch raised; an aborted request
// rejects with fetch's AbortError, one not answered within READ_TIMEOUT_MS
// with a TimeoutError. `accepts` names a status besides 2xx that is an answer.
async function get<T>(path: string, signal?: AbortSignal, accepts?: number): Promise<T> {
  const timeout = timeoutSignal(READ_TIMEOUT_MS, 'read', signal)
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      cache: 'no-store',
      headers: { Accept: 'application/json' },
      signal: timeout.signal,
    })
    if (response.ok || response.status === accepts) return (await response.json()) as T
    throw await apiError(response, `GET ${API_BASE}${path} answered HTTP ${response.status}`)
  } finally {
    timeout.clear()
  }
}

/**
 * The answer of a write route that decided something: the run-control routes
 * answer 202 (a job began) or 409 (a collision or a refusal), each with its
 * model. Every other status throws ApiError, with the server's sentence (a
 * 403 from the write guard carries one in `detail`).
 */
export interface WriteAnswer<T> {
  status: number
  body: T
}

// The write guard's token is an HttpOnly cookie the /v2 page set; it is sent
// on a same-origin request (credentials 'same-origin'). The browser adds the
// Origin header the guard compares. A write is never retried here; one
// unanswered after WRITE_TIMEOUT_MS is abandoned and rejects with a
// TimeoutError, which the page shows as a request that could not be completed.
async function write<T>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown, raw?: RawBody): Promise<WriteAnswer<T>> {
  const timeout = timeoutSignal(WRITE_TIMEOUT_MS, 'write')
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      method,
      cache: 'no-store',
      credentials: 'same-origin',
      signal: timeout.signal,
      headers: raw !== undefined
        ? { Accept: 'application/json', 'Content-Type': raw.type }
        : body === undefined
          ? { Accept: 'application/json' }
          : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: raw !== undefined ? raw.data : body === undefined ? undefined : JSON.stringify(body),
    })
    if (response.ok || response.status === 409) {
      return { status: response.status, body: (await response.json()) as T }
    }
    throw await apiError(response, `${method} ${API_BASE}${path} answered HTTP ${response.status}`)
  } finally {
    timeout.clear()
  }
}

/** A body sent as it is (a file), with its media type. */
interface RawBody { data: Blob; type: string }

const post = <T,>(path: string, body?: unknown) => write<T>('POST', path, body)
const put = <T,>(path: string, body: unknown) => write<T>('PUT', path, body)
const del = <T,>(path: string) => write<T>('DELETE', path)

/**
 * GET /config: 200 with the view, or 409 with the refusal that says why it
 * could not be built; any other status throws ApiError (a 403 from the read
 * guard carries its sentence in `detail`).
 */
async function getConfiguration(): Promise<ConfigurationResponse> {
  return get<ConfigurationResponse>('/config', undefined, 409)
}

/** A query string of the parameters that are set, '' when none is. */
function queryOf(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) if (value !== undefined) search.append(name, value)
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const api = {
  health: (signal?: AbortSignal) => get<Health>('/health', signal),
  /**
   * Start the session's configuration. A first press sends no body; a
   * collision decision sends the folder and the key of the description the
   * dialog showed, which the server compares with its own.
   */
  runStart: (decision?: { decision: StartDecision; outdir: string; key: string }) =>
    post<RunStartResponse>('/run/start', decision),
  runStop: () => post<RunStopResponse>('/run/stop'),
  /** The Configuration form of the current configuration version. */
  config: getConfiguration,
  /** Apply the edited fields' values to the configuration version the page edited. */
  configApply: (version: string, values: Record<string, ConfigValue>) =>
    put<ConfigurationResponse>('/config', { version, values }),
  /** Restore the defaults, keeping this session's identity. */
  configReset: (version: string) => post<ConfigurationResponse>('/config/reset', { version }),
  /** The saved configurations, by name and date. */
  configPresets: () => get<ConfigPresetsResponse>('/config/presets'),
  /** Save the applied configuration under a name; the live configuration does not change. */
  configPresetSave: (name: string) => post<ConfigurationResponse>('/config/presets', { name }),
  /** Load a saved configuration by its listed name. */
  configPresetLoad: (name: string, version: string) =>
    post<ConfigurationResponse>(`/config/presets/${encodeURIComponent(name)}/load`, { version }),
  /** Delete a saved configuration by its listed name. */
  configPresetDelete: (name: string) => del<ConfigurationResponse>(`/config/presets/${encodeURIComponent(name)}`),
  /** Switch offline mode for the process. */
  configOffline: (offline: boolean) => put<ConfigurationResponse>('/config/offline', { offline }),
  /** The sentence a typed path earns in one field (null: none). */
  configPathCheck: (field: string, text: string, signal?: AbortSignal) =>
    get<ConfigPathCheckResponse>(`/config/path-check${queryOf({ field, text })}`, signal),
  /**
   * The folders inside `path`, or, without one, inside the field's value or
   * the home folder; with `mode` archive, the archives a genome import reads too.
   */
  configFolders: (place: { path?: string; field?: string; mode?: FolderMode }, signal?: AbortSignal) =>
    get<ConfigFoldersResponse>(`/config/folders${queryOf(place)}`, signal),
  /** The folder the Export Results dialog opens with (this machine only). */
  exportDefaults: () => get<ExportDefaults>('/exports/defaults'),
  /**
   * Start an export into a new subfolder of `folder`: 202 with its id and its
   * job, or 409 with the refusal that says why none was started.
   */
  exportStart: (folder: string, includeRaw: boolean) =>
    post<ExportStarted | ExportRefusal>('/exports', { folder, include_raw: includeRaw }),
  /** One export as this machine reads it: its state, the folder it wrote and its sentence. */
  exportStatus: (id: string) => get<ExportStatus>(`/exports/${encodeURIComponent(id)}`),
  /** Ask a cancellable job (an export) to stop: 202 with the job, or 409 with why not. */
  jobCancel: (id: string) => post<JobView | JobCancelRefusal>(`/jobs/${encodeURIComponent(id)}/cancel`),
  /** The jobs of this process, newest first (at most 50). */
  jobs: () => get<JobsResponse>('/jobs'),
  /** One job of this process (a start, a stop); 404 once it is no longer kept. */
  job: (id: string) => get<JobView>(`/jobs/${encodeURIComponent(id)}`),
  /** The Watchlist page: stats, lists and one page of entries for the query of watchlistQuery. */
  watchlist: (query: string) => get<WatchlistResponse>(`/watchlist${query}`),
  /** Switch one watchlist file (a list) on or off: the wanted state, never a flip. */
  watchlistList: (listId: string, enabled: boolean) =>
    put<WatchlistChanged | WatchlistRefusal>(`/watchlist/lists/${encodeURIComponent(listId)}`, { enabled }),
  /** Switch every entry on or off (Enable All, Disable All). */
  watchlistAllEnabled: (enabled: boolean) =>
    put<WatchlistChanged | WatchlistRefusal>('/watchlist/entries/enabled', { all: true, enabled }),
  /**
   * Switch these entries, by their stable ids, on or off. A star says
   * whether its question was `confirmed` (409 `confirm_alert` asks it);
   * without it nothing is asked.
   */
  watchlistEntriesEnabled: (entryIds: string[], enabled: boolean, confirmed?: boolean) =>
    put<WatchlistChanged | WatchlistRefusal>('/watchlist/entries/enabled', { entry_ids: entryIds, enabled, confirmed }),
  /** Save an entry's edited fields, with the values the dialog opened with (refused when they changed since). */
  watchlistEntryEdit: (entryId: string, fields: WatchlistEntryValues, opened: WatchlistEntryValues) =>
    put<WatchlistChanged | WatchlistRefusal>(`/watchlist/entries/${encodeURIComponent(entryId)}`, { fields, opened }),
  /** Remove a custom species. */
  watchlistCustomRemove: (entryId: string) =>
    del<WatchlistChanged | WatchlistRefusal>(`/watchlist/custom/${encodeURIComponent(entryId)}`),
  /** Dismiss the note of what the watchlist service found at startup. */
  watchlistStartupNoteDismiss: () => post<WatchlistChanged | WatchlistRefusal>('/watchlist/startup-note/dismiss'),
  /** The entries of one watchlist file, in the file's order (the files section, when a list is opened). */
  watchlistListEntries: (listId: string) =>
    get<WatchlistListEntriesResponse>(`/watchlist/lists/${encodeURIComponent(listId)}/entries`),
  /** Switch a custom watchlist file off and delete it. */
  watchlistListDelete: (listId: string) =>
    del<WatchlistChanged | WatchlistRefusal>(`/watchlist/lists/${encodeURIComponent(listId)}`),
  /**
   * Import a watchlist file: its bytes are the body, its name the query.
   * 202 with the job; 409 `exists` offers the same import with `replace`.
   */
  watchlistImport: (file: Blob, name: string, replace: boolean) =>
    write<WatchlistJobStarted | WatchlistJobRefusal>(
      'POST', `/watchlist/imports${queryOf({ name, replace: replace ? 'true' : undefined })}`,
      undefined, { data: file, type: 'application/x-yaml' }),
  /** Verify Taxonomy IDs: every entry (scope all) or the entries named, as a cancellable job. */
  watchlistVerify: (databases: WatchlistDatabase[], entryIds?: string[]) =>
    post<WatchlistJobStarted | WatchlistJobRefusal>('/watchlist/verify', entryIds === undefined
      ? { scope: 'all', databases }
      : { scope: 'entries', entry_ids: entryIds, databases }),
  /** Look a species name up in NCBI and/or GTDB, as a job. */
  watchlistLookup: (name: string, databases: WatchlistDatabase[]) =>
    post<WatchlistJobStarted | WatchlistJobRefusal>('/watchlist/lookup', { name, databases }),
  /** A lookup's candidates and the record Add custom species takes (this machine only). */
  watchlistLookupResult: (jobId: string) =>
    get<WatchlistLookupResponse>(`/watchlist/lookups/${encodeURIComponent(jobId)}`),
  /** Add a custom species. */
  watchlistCustomAdd: (species: WatchlistCustomSpecies) =>
    post<WatchlistChanged | WatchlistRefusal>('/watchlist/custom', species),
  /** The Preparation page (`page` and `show` of its genome list, as the URL holds them). */
  preparation: (query: string) => get<PreparationResponse>(`/preparation${query}`),
  /**
   * Run one stage of the Prepare sequence, or all of them; `skipExisting`
   * (Run All) skips the index, the mappings and the taxonomy cache when present.
   */
  preparationRun: (stage: PrepRunStage, skipExisting?: boolean) =>
    post<PrepJobStarted | PreparationRefusal>('/preparation/run',
      skipExisting === undefined ? { stage } : { stage, skip_existing: skipExisting }),
  /** Save the operator's override of the database's taxonomy profile. */
  preparationOverride: (taxidsAreNcbi: boolean, nomenclature: string) =>
    put<PrepChanged | PreparationRefusal>('/preparation/profile-override',
      { taxids_are_ncbi: taxidsAreNcbi, nomenclature }),
  /** Clear the override: the detected profile applies again. */
  preparationOverrideClear: () => del<PrepChanged | PreparationRefusal>('/preparation/profile-override'),
  /** Check Everything: submit the readiness check; its result is read from /run/readiness. */
  preparationReadinessCheck: () => post<PrepChanged | PreparationRefusal>('/preparation/readiness-check'),
  /** Fetch one missing genome of the switched-on watchlist, by its genome taxid, as a cancellable job. */
  preparationDownload: (genomeTaxid: number) =>
    post<PrepJobStarted | PreparationRefusal>('/preparation/genomes/download', { genome_taxid: genomeTaxid }),
  /** Delete one genome of the cache with its BLAST database. */
  preparationDelete: (genomeTaxid: number) =>
    del<PrepChanged | PreparationRefusal>(`/preparation/genomes/${encodeURIComponent(genomeTaxid)}`),
  /** Delete every genome of the cache; `count` is the number the confirmation showed. */
  preparationDeleteAll: (count: number) =>
    del<PrepChanged | PreparationRefusal>(`/preparation/genomes${queryOf({ count: String(count) })}`),
  /** Import the genomes of a folder or an archive (a path the folder browser gave), as a cancellable job. */
  preparationImport: (kind: PrepImportKind, path: string) =>
    post<PrepJobStarted | PreparationRefusal>('/preparation/genomes/import', { kind, path }),
  /** Import the files of the last import that waited for a taxid, each with the taxid given. */
  preparationImportMapped: (files: PrepMappedFile[]) =>
    post<PrepJobStarted | PreparationRefusal>('/preparation/genomes/import-mapped', { files }),
  /** The files of the last import that wait for a taxid (this machine only). */
  preparationUnrecognised: () => get<PrepUnrecognisedResponse>('/preparation/genomes/unrecognised'),
  /** The Deployment page before any action (readable from another computer; no path). */
  deployment: () => get<DeploymentResponse>('/deployment'),
  /** Where an export starts: the folder, the file name and the Kraken2 database (this machine only). */
  deploymentDefaults: () => get<DeploymentDefaultsResponse>('/deployment/defaults'),
  /** The estimated size of a bundle for these options (this machine only). */
  deploymentEstimate: (engine: DeploymentEngine, preWarm: boolean) =>
    get<DeploymentEstimateResponse>(`/deployment/estimate${queryOf({ engine, pre_warm: preWarm ? 'true' : 'false' })}`),
  /** Export a bundle, as a cancellable job whose first phase is the readiness check. */
  deploymentExport: (request: DeploymentExportRequest) =>
    post<DeploymentJobStarted | DeploymentRefusal>('/deployment/export', request),
  /** Verify a bundle without installing it (a dry run), as a cancellable job. */
  deploymentVerify: (request: DeploymentVerifyRequest) =>
    post<DeploymentJobStarted | DeploymentRefusal>('/deployment/verify', request),
  /** Import a bundle into this installation, as a job cancellable until its copy starts. */
  deploymentImport: (request: DeploymentImportRequest) =>
    post<DeploymentJobStarted | DeploymentRefusal>('/deployment/import', request),
  /** A deployment job's details: paths, warnings, blockers, what waits for a confirmation (this machine only). */
  deploymentJob: (id: string) => get<DeploymentDetail>(`/deployment/jobs/${encodeURIComponent(id)}`),
  runStatus: () => get<RunStatusResponse>('/run/status'),
  verdict: () => get<VerdictResponse>('/verdict'),
  samples: () => get<SamplesResponse>('/samples'),
  alerts: () => get<AlertsResponse>('/alerts'),
  alertSamples: (taxid: number) => get<AlertSamplesResponse>(`/alerts/${encodeURIComponent(taxid)}/samples`),
  /** Acknowledge one alert: 200 with the sentence, or 409 with the refusal. */
  alertAcknowledge: (request: AcknowledgeRequest) => post<AckChanged | AckRefusal>('/alerts/acknowledge', request),
  readiness: () => get<ReadinessResponse>('/run/readiness'),
  /** Undefined sample means All Samples. */
  organisms: (sample: string | undefined) =>
    get<OrganismsResponse>(sample === undefined ? '/organisms' : `/samples/${encodeURIComponent(sample)}/organisms`),
  /** Whether an organism can be validated now and why not, the methods, and the validation that runs. */
  validationOffer: () => get<OnDemandView>('/validation/on-demand'),
  /** Validate the organism whose reads are counted under `taxid`. */
  organismValidate: (taxid: number, request: OnDemandRequest) =>
    post<OnDemandJobStarted | OnDemandRefusal>(`/organisms/${encodeURIComponent(taxid)}/validate`, request),
  /** Put the organism whose reads are counted under `taxid` on the watchlist, or take it off (409 `confirm_alert` asks first). */
  organismWatched: (taxid: number, request: { sample: string | null; watched: boolean; confirmed?: boolean }) =>
    put<WatchlistChanged | WatchlistRefusal>(`/organisms/${encodeURIComponent(taxid)}/watched`, request),
  /** What a finished validation said; 404 when the server holds no result of this job. */
  validationOutcome: (jobId: string) => get<OnDemandResult>(`/validation/on-demand/jobs/${encodeURIComponent(jobId)}`),
  /** Undefined sample means All Samples. */
  dashboard: (sample: string | undefined) =>
    get<DashboardResponse>(sample === undefined ? '/dashboard' : `/samples/${encodeURIComponent(sample)}/dashboard`),
  sampleTable: () => get<SampleTableResponse>('/dashboard/samples'),
  notices: () => get<NoticesResponse>('/run/notices'),
  /** The Pathogen Report one control opens, by the number it carries; undefined sample means All Samples. */
  report: (kind: ReportRoute, key: number, sample: string | undefined) =>
    get<PathogenReportResponse>(`${REPORT_ROUTES[kind]}/${encodeURIComponent(key)}/report${
      sample === undefined ? '' : `?sample=${encodeURIComponent(sample)}`}`),
  /** The Reports page of the whole run; it does not follow the selected sample. */
  reports: () => get<ReportsResponse>('/reports'),
  /** The Quality Control view of one sample; undefined sample means All Samples. */
  qc: (sample: string | undefined) =>
    get<QcResponse>(sample === undefined ? '/qc' : `/samples/${encodeURIComponent(sample)}/qc`),
  /** The Sample Breakdown of the whole run; it does not follow the selected sample. */
  qcTable: () => get<QcTableResponse>('/qc/samples'),
  /** The processing charts of the whole run; they do not follow the selected sample. */
  qcCharts: () => get<QcChartsResponse>('/qc/charts'),
  /** The Taxonomy page of one sample (undefined: All Samples) with the query of its settings (taxonomyQuery). */
  taxonomy: (sample: string | undefined, query: string) =>
    get<TaxonomyResponse>(`${sample === undefined ? '/taxonomy' : `/samples/${encodeURIComponent(sample)}/taxonomy`}${query}`),
  /** The Validation page of one sample (undefined: All Samples) with the query of its view settings (validationQuery). */
  validation: (sample: string | undefined, query: string) =>
    get<ValidationResponse>(`${validationPath(sample)}${query}`),
  /** The per-read detail of one BLAST result (its sample and taxid) with the query of validationReadsQuery. */
  validationReads: (sample: string, taxid: number, query: string) =>
    get<ValidationReadsResponse>(`${validationReadsPath(sample, taxid)}${query}`),
  /** The Genome Coverage section of one sample (undefined: All Samples) with the query of its view settings (validationQuery). */
  validationCoverage: (sample: string | undefined, query: string) =>
    get<ValidationCoverageResponse>(`${validationCoveragePath(sample)}${query}`),
  /** One coverage result's plots and statistics (its sample and taxid) with the query of validationCoverageDetailQuery. */
  validationCoverageDetail: (sample: string, taxid: number, query: string) =>
    get<ValidationCoverageDetailResponse>(`${validationResultPath(sample, taxid)}/coverage${query}`),
  /** The Consensus section of one sample (undefined: All Samples), with the view of validationQuery (the run so far in either; the single-batch view adds a sentence saying so). */
  validationConsensus: (sample: string | undefined, query: string) =>
    get<ValidationConsensusResponse>(`${validationPath(sample)}/consensus${query}`),
}

/** The route of one validation result: its sample and the pipeline's taxid. */
export function validationResultPath(sample: string, taxid: number): string {
  return `/samples/${encodeURIComponent(sample)}/validation/${encodeURIComponent(taxid)}`
}

/**
 * The coverage detail's query string: the view settings (validationQuery)
 * and the confidence filter and depth threshold as the URL holds them (the
 * server normalises and states what it applied); each left out when absent.
 */
export function validationCoverageDetailQuery(
  settings: ValidationSettingsText, numbers: { min_mapq?: string; depth?: string },
): string {
  const params = new URLSearchParams(validationQuery(settings))
  if (numbers.min_mapq !== undefined) params.append('min_mapq', numbers.min_mapq)
  if (numbers.depth !== undefined) params.append('depth', numbers.depth)
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** The Genome Coverage section's route of one sample, or of All Samples (undefined). */
export function validationCoveragePath(sample: string | undefined): string {
  return `${validationPath(sample)}/coverage`
}

/** The per-read route of one BLAST result: its sample and the pipeline's taxid. */
export function validationReadsPath(sample: string, taxid: number): string {
  return `${validationResultPath(sample, taxid)}/reads`
}

/**
 * The per-read query string: the view settings (validationQuery) and the
 * first row of the page, left out at 0.
 */
export function validationReadsQuery(settings: ValidationSettingsText, offset: number): string {
  const params = new URLSearchParams(validationQuery(settings))
  if (offset > 0) params.append('offset', String(offset))
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** The Validation page's route of one sample, or of All Samples (undefined). */
export function validationPath(sample: string | undefined): string {
  return sample === undefined ? '/validation' : `/samples/${encodeURIComponent(sample)}/validation`
}

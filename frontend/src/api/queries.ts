// One hook per API route. Data is fetched once and kept until it is marked
// stale (staleTime Infinity) by ConnectionProvider: on a stream event, and
// every POLL_INTERVAL_MS while the page has no stream and the server answers.
// The queries carry no refetchInterval of their own, except where nothing
// announces a change (the run status while `controls.start.recheck`, whether a
// validation is possible while its `recheck`, the Preparation and the
// Deployment page). A refetch keeps the
// previous answer on screen: that is TanStack Query's behaviour for a refetch
// on the same key, and keepPreviousData is deliberately not used, because it
// would show one organism's samples under another's taxid while a new key loads.

import { skipToken, useQuery, useQueryClient, type Query } from '@tanstack/react-query'

import {
  api, ApiError, type ReportRoute, type TaxonomyResponse, type ValidationConsensusResponse, type ValidationCoverageDetailResponse,
  type ValidationCoverageResponse, type ValidationReadsResponse,
  type ValidationResponse, type WatchlistResponse, type PreparationResponse, type FolderMode, type DeploymentResponse,
  type DeploymentEngine,
} from './client'
import { keys } from './keys'

export { keys }

/**
 * A failed read is tried twice more, one that was not answered within
 * READ_TIMEOUT_MS once more: the view is then marked "Not current" about a
 * minute after the read was sent.
 */
function retryRead(failures: number, error: Error): boolean {
  return failures < (error.name === 'TimeoutError' ? 1 : 2)
}

const shared = { staleTime: Infinity, retry: retryRead, refetchOnWindowFocus: false } as const
/**
 * An answer about the filesystem (a path check, a folder listing) is not
 * kept: no event says that the filesystem changed, so each new observer asks
 * the server again.
 */
const askedEachTime = { staleTime: 0, gcTime: 0 } as const

/** How often the run status is read again while Start's reason ends without an event. */
export const START_RECHECK_MS = 10_000

/**
 * The run status (GET /run/status). Its events mark it stale, with one
 * exception the server names (`controls.start.recheck`): Start is refused
 * because of a bundle import or an on-demand validation, whose end in another
 * process announces nothing. While that is so, a visible page asks again
 * every START_RECHECK_MS.
 */
export function useRunStatus() {
  return useQuery({
    ...shared,
    queryKey: keys.runStatus,
    queryFn: api.runStatus,
    refetchInterval: (query) => (query.state.data?.controls.start.recheck === true ? START_RECHECK_MS : false),
    refetchIntervalInBackground: false,
  })
}

export function useVerdict() {
  return useQuery({ ...shared, queryKey: keys.verdict, queryFn: api.verdict })
}

export function useSamples() {
  return useQuery({ ...shared, queryKey: keys.samples, queryFn: api.samples })
}

export function useAlerts() {
  return useQuery({ ...shared, queryKey: keys.alerts, queryFn: api.alerts })
}

/**
 * One job this page started and follows (null: none). Its events (job.progress,
 * job.done) mark it stale; a 404 means the server no longer keeps it, which
 * asking again cannot change, so it is not retried.
 */
export function useJob(id: string | null) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.job(id ?? ''),
    queryFn: id === null ? skipToken : () => api.job(id),
  })
}

/**
 * The jobs of this process (GET /jobs), read afresh each time a page that
 * looks for its own running jobs opens (`enabled`): the Watchlist page takes
 * up a verification or an import that a reload or another tab started. Not
 * retried: a page without the list follows only the jobs it starts.
 */
export function useJobs(enabled: boolean) {
  return useQuery({ ...shared, ...askedEachTime, retry: false, queryKey: keys.jobs, queryFn: api.jobs, enabled })
}

/**
 * The folder the Export Results dialog opens with (GET /exports/defaults),
 * requested only while `enabled` (the dialog is open). The results folder can
 * change without an event this page follows, so it is asked again each time
 * the dialog opens. A refusal by the read guard (403) is not retried.
 */
export function useExportDefaults(enabled: boolean) {
  return useQuery({
    ...shared,
    ...askedEachTime,
    retry: (failures: number, error: Error) => !(error instanceof ApiError && error.status === 403) && shared.retry(failures, error),
    queryKey: keys.exportDefaults,
    queryFn: api.exportDefaults,
    enabled,
  })
}

/**
 * One export as this machine reads it (GET /exports/{id}): its state, the
 * folder it wrote and its sentence, which the dialog states once the export's
 * job has ended (`enabled`). The job's own outcome text names no folder, so
 * the dialog's final sentence comes from here. Its job's events mark it
 * stale. A 404 (the server no longer holds the export) or a 403 is not retried.
 */
export function useExportStatus(id: string | null, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) =>
      !isGone(error) && !(error instanceof ApiError && error.status === 403) && shared.retry(failures, error),
    queryKey: keys.exportStatus(id ?? ''),
    queryFn: id !== null && enabled ? () => api.exportStatus(id) : skipToken,
  })
}

/**
 * The Configuration form of the current configuration version (GET /config):
 * the view, or the refusal that says why it could not be built.
 */
export function useConfiguration() {
  return useQuery({
    ...shared,
    // A refusal by the read guard (403) is not changed by asking again.
    retry: (failures: number, error: Error) => !(error instanceof ApiError && error.status === 403) && shared.retry(failures, error),
    queryKey: keys.config,
    queryFn: api.config,
  })
}

/**
 * The Watchlist page (GET /watchlist) for the query of watchlistQuery. The
 * route answers 200 with a view whose `state` says when the watchlist could
 * not be read. `config.changed` (which carries the watchlist's version) marks
 * it stale, and a change made from the page refetches it.
 */
export function useWatchlist(query: string) {
  return useQuery({
    ...shared,
    queryKey: keys.watchlist(query),
    queryFn: () => api.watchlist(query),
    // Every key is a page or a search of the one watchlist: while another is
    // asked for, the page shown stays drawn (isPlaceholderData), so the
    // controls keep the focus and a notice is not lost; it mislabels nothing.
    placeholderData: (previous: WatchlistResponse | undefined) => previous,
  })
}

/**
 * The entries of one watchlist file (GET /watchlist/lists/{id}/entries),
 * requested only while the list is opened. A change of the watchlist marks
 * it stale with the page (the prefix of keys.watchlistAll).
 */
export function useWatchlistListEntries(listId: string) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.watchlistListEntries(listId),
    queryFn: () => api.watchlistListEntries(listId),
  })
}

/**
 * One lookup's result (GET /watchlist/lookups/{job_id}), read once its job
 * has ended (`enabled`); its job's events mark it stale. A 404 (the server
 * no longer holds it) or a 403 (read from another computer) is not retried.
 */
export function useWatchlistLookup(jobId: string | null, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) =>
      !isGone(error) && !(error instanceof ApiError && error.status === 403) && shared.retry(failures, error),
    queryKey: keys.watchlistLookup(jobId ?? ''),
    queryFn: jobId !== null && enabled ? () => api.watchlistLookupResult(jobId) : skipToken,
  })
}

/**
 * The saved configurations (GET /config/presets), requested only while
 * `enabled` (the Load dialog is open). A Save or a Delete in another tab
 * moves no configuration version, so no event says the list changed: it is
 * asked again each time the dialog opens, as Dash's is.
 */
export function useConfigPresets(enabled = true) {
  return useQuery({ ...shared, ...askedEachTime, queryKey: keys.configPresets, queryFn: api.configPresets, enabled })
}

/**
 * The sentence the text `text` earns in the path field `field`
 * (GET /config/path-check), requested only while `enabled`. Each text has its
 * own key; an answer about another text is never shown for this one. The
 * answer describes the filesystem, which changes without an event (a drive
 * mounted, a run filling a folder), so a text typed again is asked again.
 */
export function useConfigPathCheck(field: string, text: string, enabled: boolean) {
  return useQuery({
    ...shared,
    ...askedEachTime,
    queryKey: keys.configPathCheck(field, text),
    queryFn: ({ signal }) => api.configPathCheck(field, text, signal),
    enabled,
  })
}

/**
 * The folders inside one folder (GET /config/folders): `path` when given,
 * else the field's value or the home folder; requested only while `enabled`
 * (the folder dialog is open). Asked again each time the dialog opens. In
 * `archive` mode the listing holds the archives a genome import reads too.
 */
export function useConfigFolders(path: string | undefined, field: string | undefined, enabled: boolean,
  mode: FolderMode = 'folder') {
  // The folder mode is the server's default and is not sent.
  const files = mode === 'folder' ? undefined : mode
  return useQuery({
    ...shared,
    ...askedEachTime,
    queryKey: keys.configFolders(path, field, files),
    queryFn: ({ signal }) => api.configFolders({ path, field: path === undefined ? field : undefined, mode: files }, signal),
    enabled,
  })
}

/** How often the Deployment page is read again while it is visible. */
export const DEPLOYMENT_POLL_MS = 10_000

/** A refusal by the read guard (403, a page from another computer) is not changed by asking again. */
const notRefused = (failures: number, error: Error) =>
  !(error instanceof ApiError && error.status === 403) && shared.retry(failures, error)

/**
 * The Deployment page (GET /deployment). An export or an import started from
 * Dash or the command line announces no event, so the page is read every
 * 10 s while visible, as the Preparation page is; a job's end, the run status
 * and the configuration mark it stale too.
 */
export function useDeployment() {
  return useQuery({
    ...shared,
    queryKey: keys.deployment,
    queryFn: api.deployment,
    refetchInterval: DEPLOYMENT_POLL_MS,
    refetchIntervalInBackground: false,
    placeholderData: (previous: DeploymentResponse | undefined) => previous,
  })
}

/** Where an export starts (GET /deployment/defaults, this machine only), asked each time the page opens. */
export function useDeploymentDefaults() {
  return useQuery({ ...shared, ...askedEachTime, retry: notRefused, queryKey: keys.deploymentDefaults, queryFn: api.deploymentDefaults })
}

/** The estimated size of a bundle for the options chosen (GET /deployment/estimate, this machine only). */
export function useDeploymentEstimate(engine: DeploymentEngine, preWarm: boolean) {
  return useQuery({
    ...shared,
    ...askedEachTime,
    retry: notRefused,
    queryKey: keys.deploymentEstimate(engine, preWarm),
    queryFn: () => api.deploymentEstimate(engine, preWarm),
  })
}

/**
 * A deployment job's details (GET /deployment/jobs/{id}, this machine only),
 * read once the job has ended (`enabled`). A 404 (the server no longer holds
 * the job) or a 403 (another computer) is not retried: the page then states
 * the job's own outcome, which names no path.
 */
export function useDeploymentJobDetail(id: string | null, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && notRefused(failures, error),
    queryKey: keys.deploymentJob(id ?? ''),
    queryFn: id !== null && enabled ? () => api.deploymentJob(id) : skipToken,
  })
}

/** How often the offer of a validation is read again while its reason ends without an event. */
export const VALIDATION_OFFER_RECHECK_MS = 10_000

/**
 * Whether an organism can be validated now (GET /validation/on-demand), read
 * afresh each time it is `enabled` (its dialog opens). Its events mark it
 * stale; while the server says that the reason it gives ends without one
 * (`recheck`: what another process runs), a visible page asks again every
 * VALIDATION_OFFER_RECHECK_MS.
 */
export function useValidationOffer(enabled: boolean) {
  return useQuery({
    ...shared,
    ...askedEachTime,
    queryKey: keys.validationOffer,
    queryFn: api.validationOffer,
    enabled,
    refetchInterval: (query) => (query.state.data?.recheck === true ? VALIDATION_OFFER_RECHECK_MS : false),
    refetchIntervalInBackground: false,
  })
}

/**
 * What a finished validation said (GET /validation/on-demand/jobs/{id}), read
 * once its job has ended with an outcome (`enabled`). A 404 (the server no
 * longer holds it) is not retried: the page then states the job's own outcome.
 */
export function useValidationOutcome(jobId: string | null, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.validationOutcome(jobId ?? ''),
    queryFn: jobId !== null && enabled ? () => api.validationOutcome(jobId) : skipToken,
  })
}

/** How often the Preparation page is read again while it is visible (D10). */
export const PREPARATION_POLL_MS = 10_000

/**
 * The Preparation page (GET /preparation) for the query of its genome list.
 * A change made in Dash or by the command line (a stage run, a scan, a
 * genome fetched) announces no event, so the page is read again every
 * PREPARATION_POLL_MS while it is visible (D10); a job's end and a change of
 * the configuration or the watchlist mark it stale too (events.ts).
 */
export function usePreparation(query: string) {
  return useQuery({
    ...shared,
    queryKey: keys.preparation(query),
    queryFn: () => api.preparation(query),
    refetchInterval: PREPARATION_POLL_MS,
    refetchIntervalInBackground: false,
    placeholderData: (previous: PreparationResponse | undefined) => previous,
  })
}

/**
 * The files of the last genome import that wait for a taxid (GET
 * /preparation/genomes/unrecognised; this machine only). The import's end
 * reads it again (it is under the Preparation page's prefix). A refusal by
 * the read guard (403, a page from another computer) is not retried; the
 * page then lists nothing.
 */
export function usePrepUnrecognised() {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !(error instanceof ApiError && error.status === 403) && shared.retry(failures, error),
    queryKey: keys.preparationUnrecognised,
    queryFn: api.preparationUnrecognised,
  })
}

export function useReadiness() {
  return useQuery({ ...shared, queryKey: keys.readiness, queryFn: api.readiness })
}

/** True for the answer the server gives when the card has left the panel. */
export function isGone(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404
}

/**
 * The samples behind one alert; fetched only when `enabled` and `taxid` is
 * set. A 404 means the card is no longer in the panel the server holds, and
 * asking again cannot change that, so it is not retried.
 */
export function useAlertSamples(taxid: number | null, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.alertSamples(taxid ?? -1),
    queryFn: enabled && taxid !== null ? () => api.alertSamples(taxid) : skipToken,
  })
}

/**
 * The Organisms page of one sample, or of All Samples when `sample` is
 * undefined. Each sample has its own key and the previous one is never shown
 * while a new key loads. A 404 means the server holds no such sample, and
 * asking again cannot change that, so it is not retried; the error carries
 * the server's sentence (`ApiError.detail`).
 */
export function useOrganisms(sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.organisms(sample),
    queryFn: () => api.organisms(sample),
  })
}

/**
 * The Dashboard's tiles (and the quality card, the waiting banner and the
 * time the results last changed) of one sample, or of All Samples when
 * `sample` is undefined; a 404 (no such sample) is not retried, as for the
 * Organisms page.
 */
export function useDashboard(sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.dashboard(sample),
    queryFn: () => api.dashboard(sample),
  })
}

export function useSampleTable() {
  return useQuery({ ...shared, queryKey: keys.sampleTable, queryFn: api.sampleTable })
}

/** The Reports page of the whole run (GET /reports). */
export function useReports() {
  return useQuery({ ...shared, queryKey: keys.reports, queryFn: api.reports })
}

/**
 * The Quality Control view of one sample, or of All Samples when `sample` is
 * undefined; each sample has its own key and the previous one is never shown
 * while a new key loads. A 404 (no such sample) is not retried.
 */
export function useQc(sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.qc(sample),
    queryFn: () => api.qc(sample),
  })
}

/** The Sample Breakdown (GET /qc/samples): the whole run, whatever sample is selected. */
export function useQcTable() {
  return useQuery({ ...shared, queryKey: keys.qcTable, queryFn: api.qcTable })
}

/**
 * The processing charts (GET /qc/charts): the whole run, whatever sample is
 * selected. Requested only while a component that calls this is mounted, so
 * the charts section asks for them when it is opened.
 */
export function useQcCharts() {
  return useQuery({ ...shared, queryKey: keys.qcCharts, queryFn: api.qcCharts })
}

export function useNotices() {
  return useQuery({ ...shared, queryKey: keys.notices, queryFn: api.notices })
}

/**
 * The Pathogen Report one control opens (`opening`, null: none, no request),
 * for the selected sample or All Samples (undefined). A 404 means the view the
 * control belongs to no longer shows that number, and asking again cannot
 * change that, so it is not retried; the error carries the server's sentence.
 */
export function usePathogenReport(opening: { kind: ReportRoute; key: number } | null, sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: opening === null ? keys.reportAll : keys.report(opening.kind, opening.key, sample),
    queryFn: opening === null ? skipToken : () => api.report(opening.kind, opening.key, sample),
  })
}

/** The selection a taxonomy key names: its tag and, for one sample, the sample. */
function taxonomySelection(key: readonly unknown[]): string {
  return JSON.stringify(key[1] === 'sample' ? key.slice(1, 3) : key.slice(1, 2))
}

/**
 * The Taxonomy page of one sample, or of All Samples when `sample` is
 * undefined, with the settings in `query` (taxonomyQuery of the URL's
 * settings). Each settings text has its own key. While the chart of new
 * settings is requested for the same selection, the previous answer stays on
 * screen (`isPlaceholderData`); a new selection starts from loading, never
 * from another sample's chart. A 404 (no such sample) is not retried.
 */
export function useTaxonomy(sample: string | undefined, query: string) {
  const queryKey = keys.taxonomy(sample, query)
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey,
    queryFn: () => api.taxonomy(sample, query),
    placeholderData: (previous: TaxonomyResponse | undefined, previousQuery?: Query<TaxonomyResponse, Error, TaxonomyResponse, readonly unknown[]>) =>
      previousQuery !== undefined && taxonomySelection(previousQuery.queryKey) === taxonomySelection(queryKey) ? previous : undefined,
  })
}

/** The selection a validation key names: its tag and, for one sample, the sample. */
function validationSelection(key: readonly unknown[]): string {
  return JSON.stringify(key[1] === 'sample' ? key.slice(1, 3) : key.slice(1, 2))
}

/**
 * The Validation page of one sample, or of All Samples when `sample` is
 * undefined, with the view settings in `query` (validationQuery of the URL's
 * settings). Each selection and view has its own key. While another view or
 * batch of the same selection is requested, the previous answer stays on
 * screen (`isPlaceholderData`), so the view controls stay where the operator
 * is working; a new selection starts from loading, never from another
 * sample's results. A 404 (no such sample) is not retried. Requested only
 * while `enabled` (the Sequence Matching sub-tab is shown).
 */
export function useValidation(sample: string | undefined, query: string, enabled = true) {
  const queryKey = keys.validation(sample, query)
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey,
    queryFn: () => api.validation(sample, query),
    enabled,
    placeholderData: (previous: ValidationResponse | undefined, previousQuery?: Query<ValidationResponse, Error, ValidationResponse, readonly unknown[]>) =>
      previousQuery !== undefined && validationSelection(previousQuery.queryKey) === validationSelection(queryKey) ? previous : undefined,
  })
}

/**
 * The per-read detail of one BLAST result (its sample and taxid) with the
 * query of the view settings and the page (validationReadsQuery); requested
 * only while `enabled` (its section is open). Each result and page has its
 * own key. While another page of the same result is requested, the previous
 * page stays on screen (`isPlaceholderData`); another result starts from
 * loading. The detail reads the run-so-far file whatever the view, so
 * another view of the same result also keeps it until the answer arrives. A
 * 404 (the result left the view) is not retried.
 */
export function useValidationReads(sample: string, taxid: number, query: string, enabled: boolean) {
  const queryKey = keys.validationReads(sample, taxid, query)
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey,
    queryFn: () => api.validationReads(sample, taxid, query),
    enabled,
    placeholderData: (previous: ValidationReadsResponse | undefined, previousQuery?: Query<ValidationReadsResponse, Error, ValidationReadsResponse, readonly unknown[]>) =>
      previousQuery !== undefined && previousQuery.queryKey[2] === sample && previousQuery.queryKey[3] === taxid
        ? previous : undefined,
  })
}

/** The selection a coverage key names: its tag and, for one sample, the sample. */
function coverageSelection(key: readonly unknown[]): string {
  return JSON.stringify(key[2] === 'sample' ? key.slice(2, 4) : key.slice(2, 3))
}

/**
 * The Genome Coverage section of one sample, or of All Samples when `sample`
 * is undefined, with the view settings in `query`; requested only while
 * `enabled` (its sub-tab is shown). Each selection and view has its own key;
 * another view or batch of the same selection keeps the previous answer on
 * screen (`isPlaceholderData`), a new selection starts from loading. A 404
 * (no such sample) is not retried.
 */
export function useValidationCoverage(sample: string | undefined, query: string, enabled: boolean) {
  const queryKey = keys.validationCoverage(sample, query)
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey,
    queryFn: () => api.validationCoverage(sample, query),
    enabled,
    placeholderData: (previous: ValidationCoverageResponse | undefined, previousQuery?: Query<ValidationCoverageResponse, Error, ValidationCoverageResponse, readonly unknown[]>) =>
      previousQuery !== undefined && coverageSelection(previousQuery.queryKey) === coverageSelection(queryKey) ? previous : undefined,
  })
}

/**
 * One coverage result's plots and statistics (its sample and taxid) with
 * the query of the view and the two numbers (validationCoverageDetailQuery);
 * requested only while `enabled`. Each result and query has its own key.
 * Another view, filter or threshold of the same result keeps the previous
 * plots on screen (`isPlaceholderData`); another result starts from loading.
 * A 404 (the result left the view) is not retried.
 */
export function useValidationCoverageDetail(sample: string, taxid: number, query: string, enabled: boolean) {
  const queryKey = keys.validationCoverageDetail(sample, taxid, query)
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey,
    queryFn: () => api.validationCoverageDetail(sample, taxid, query),
    enabled,
    placeholderData: (previous: ValidationCoverageDetailResponse | undefined, previousQuery?: Query<ValidationCoverageDetailResponse, Error, ValidationCoverageDetailResponse, readonly unknown[]>) =>
      previousQuery !== undefined && previousQuery.queryKey[1] === sample && previousQuery.queryKey[2] === taxid
        ? previous : undefined,
  })
}

/**
 * The Consensus section of one sample, or of All Samples when `sample` is
 * undefined; requested only while `enabled` (its sub-tab is shown). A new
 * selection starts from loading. A 404 (no such sample) is not retried.
 */
export function useValidationConsensus(sample: string | undefined, query: string, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && shared.retry(failures, error),
    queryKey: keys.validationConsensus(sample, query),
    queryFn: (): Promise<ValidationConsensusResponse> => api.validationConsensus(sample, query),
    enabled,
  })
}

/** The most recent of the answers held under `prefix`, or undefined. */
function latestUnder<T>(client: ReturnType<typeof useQueryClient>, prefix: readonly unknown[]): T | undefined {
  let latest: { at: number; data: T } | undefined
  for (const q of client.getQueryCache().findAll({ queryKey: prefix })) {
    const data = q.state.data as T | undefined
    if (data !== undefined && (latest === undefined || q.state.dataUpdatedAt > latest.at)) {
      latest = { at: q.state.dataUpdatedAt, data }
    }
  }
  return latest?.data
}

/**
 * The most recent Genome Coverage answer held for any view of this
 * selection (undefined: All Samples), or undefined: the coverage sub-tab
 * draws its banner and view controls from it when the requested view failed
 * before answering, as the Sequence Matching sub-tab does with
 * useLastValidationOfSelection.
 */
export function useLastValidationCoverageOfSelection(sample: string | undefined): ValidationCoverageResponse | undefined {
  const client = useQueryClient()
  return latestUnder(client, keys.validationCoverage(sample, '').slice(0, sample === undefined ? 3 : 4))
}

/**
 * The most recent answer held for any view of this selection (undefined: All
 * Samples), or undefined. The page draws its view controls and banner from it
 * when the requested view failed before answering, so the operator can choose
 * another view; it is never shown as that view's results.
 */
export function useLastValidationOfSelection(sample: string | undefined): ValidationResponse | undefined {
  const client = useQueryClient()
  return latestUnder(client, keys.validation(sample, '').slice(0, sample === undefined ? 2 : 3))
}

import type { components } from '../api/schema'
import indexJson from '@fixtures/index.json'

type Schemas = components['schemas']

type Bodies = {
  verdict: Schemas['VerdictResponse']
  alerts: Schemas['AlertsResponse']
  // The answers of POST /alerts/acknowledge: 200 (changed) and 409 (refusal).
  acknowledge_changed: Schemas['AckChanged']
  acknowledge_refusal: Schemas['AckRefusal']
  run_status: Schemas['RunStatusResponse']
  samples: Schemas['SamplesResponse']
  readiness: Schemas['ReadinessResponse']
  organisms: Schemas['OrganismsResponse']
  dashboard: Schemas['DashboardResponse']
  dashboard_samples: Schemas['SampleTableResponse']
  notices: Schemas['NoticesResponse']
  pathogen_report: Schemas['PathogenReportResponse']
  reports: Schemas['ReportsResponse']
  qc: Schemas['QcResponse']
  qc_samples: Schemas['QcTableResponse']
  qc_charts: Schemas['QcChartsResponse']
  taxonomy: Schemas['TaxonomyResponse']
  validation: Schemas['ValidationResponse']
  validation_reads: Schemas['ValidationReadsResponse']
  validation_coverage: Schemas['ValidationCoverageResponse']
  validation_coverage_detail: Schemas['ValidationCoverageDetailResponse']
  validation_consensus: Schemas['ValidationConsensusResponse']
  // The answers of POST /run/start (start_*) and POST /run/stop (stop_*).
  run_control: Schemas['RunStartResponse'] | Schemas['RunStopResponse']
  // One job (queued, running, done, failed, export_*), the list (list) or a
  // refused cancel (cancel_refused_*).
  jobs: Schemas['JobView'] | Schemas['JobsResponse'] | Schemas['JobCancelRefusal']
  // The answers of the export routes: GET /exports/defaults (defaults*),
  // POST /exports (started, refusal_*) and GET /exports/{id} (status_*).
  exports: Schemas['ExportDefaults'] | Schemas['ExportStarted'] | Schemas['ExportRefusal'] | Schemas['ExportStatus']
  // The answers of GET /config and of its writes (200 view, 409 refusal or stale).
  configuration: Schemas['ConfigurationResponse']
  config_presets: Schemas['ConfigPresetsResponse']
  // GET /watchlist and GET /watchlist/lists/{list_id}/entries.
  watchlist: Schemas['WatchlistResponse']
  watchlist_entries: Schemas['WatchlistListEntriesResponse']
  // The answers of the watchlist write routes: 200 (changed) and 409 (refusal).
  watchlist_changed: Schemas['WatchlistChanged']
  watchlist_refusal: Schemas['WatchlistRefusal']
  // The answers of the watchlist job routes: 202 (started) and 409 (refusal),
  // and GET /watchlist/lookups/{job_id}.
  watchlist_job_started: Schemas['WatchlistJobStarted']
  watchlist_job_refusal: Schemas['WatchlistJobRefusal']
  watchlist_lookup: Schemas['WatchlistLookupResponse']
  // GET /preparation.
  preparation: Schemas['PreparationResponse']
  // The answers of the Preparation write routes: 202 (a job started), 200
  // (changed) and 409 (refusal), and GET /preparation/genomes/unrecognised.
  preparation_job_started: Schemas['PrepJobStarted']
  preparation_changed: Schemas['PrepChanged']
  preparation_refusal: Schemas['PreparationRefusal']
  preparation_unrecognised: Schemas['PrepUnrecognisedResponse']
  // GET /deployment, /deployment/defaults, /deployment/estimate and
  // /deployment/jobs/{job_id}; the answers of the Deployment write routes:
  // 202 (a job started) and 409 (refusal).
  deployment: Schemas['DeploymentResponse']
  deployment_defaults: Schemas['DeploymentDefaultsResponse']
  deployment_estimate: Schemas['DeploymentEstimateResponse']
  deployment_detail: Schemas['DeploymentDetail']
  deployment_job_started: Schemas['DeploymentJobStarted']
  deployment_refusal: Schemas['DeploymentRefusal']
  // GET /validation/on-demand and /validation/on-demand/jobs/{job_id}; the
  // answers of POST /organisms/{taxid}/validate: 202 (a job started) and 409
  // (refusal).
  on_demand: Schemas['OnDemandView']
  on_demand_job_started: Schemas['OnDemandJobStarted']
  on_demand_refusal: Schemas['OnDemandRefusal']
  on_demand_result: Schemas['OnDemandResult']
}
type Index = Record<keyof Bodies, string[]>
export type BodyOf<G extends keyof Bodies> = Bodies[G]

export const index: Index = indexJson

// Every fixture file is bundled statically, so one added later appears without an edit.
const files = import.meta.glob('@fixtures/*.json', { eager: true, import: 'default' })

export function fixture<G extends keyof Index>(group: G, name: string): BodyOf<G> {
  if (!index[group].includes(name)) throw new Error(`fixture ${group}.${name} is not in the index`)
  const key = Object.keys(files).find((k) => k.endsWith(`/${group}.${name}.json`))
  if (!key) throw new Error(`fixture file ${group}.${name}.json was not found`)
  return files[key] as BodyOf<G>
}

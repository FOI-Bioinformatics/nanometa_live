// Query keys. Defined apart from queries.ts so that events.ts can map event
// types to keys without an import cycle (queries -> connection -> events).
// Import them from queries.ts.

export const keys = {
  runStatus: ['run', 'status'],
  verdict: ['verdict'],
  samples: ['samples'],
  alerts: ['alerts'],
  alertSamples: (taxid: number) => ['alerts', taxid, 'samples'] as const,
  readiness: ['run', 'readiness'],
  // The jobs of this process (a start, a stop): one prefix for the list and
  // every job, which the job events mark stale.
  jobsAll: ['jobs'],
  jobs: ['jobs', 'list'],
  job: (id: string) => ['jobs', 'one', id] as const,
  // One export as this machine reads it (GET /exports/{id}), under the jobs
  // prefix so that the job events of its job mark it stale too.
  exportStatus: (id: string) => ['jobs', 'export', id] as const,
  // The folder the Export Results dialog opens with.
  exportDefaults: ['export-defaults'],
  // One prefix for every organisms query, so that one prefix key marks them all
  // stale. All Samples and a sample are told apart by a tag, so a sample named
  // 'all' or 'sample' cannot collide with either.
  organismsAll: ['organisms'],
  organisms: (sample: string | undefined) =>
    (sample === undefined ? ['organisms', 'all'] : ['organisms', 'sample', sample]) as readonly unknown[],
  // The Dashboard's tiles, one prefix for All Samples and every sample, tagged
  // as the organisms keys are. The sample table and the general alerts have
  // keys of their own: they do not follow the run status as the tiles do.
  dashboardAll: ['dashboard'],
  dashboard: (sample: string | undefined) =>
    (sample === undefined ? ['dashboard', 'all'] : ['dashboard', 'sample', sample]) as readonly unknown[],
  sampleTable: ['sample-table'],
  notices: ['notices'],
  // The Pathogen Report, one prefix for every opening; the sample is tagged as
  // in the organisms keys.
  reportAll: ['report'],
  // The Reports page (the run's pipeline reports, assembly and abundance), not
  // the Pathogen Report above: a different first element, so neither prefix
  // marks the other stale.
  reports: ['reports'],
  report: (kind: string, key: number, sample: string | undefined) =>
    (sample === undefined ? ['report', kind, key, 'all'] : ['report', kind, key, 'sample', sample]) as readonly unknown[],
  // The Quality Control page: one prefix for every QC query. The view of a
  // selection (All Samples or one sample, tagged as the organisms keys are)
  // has a prefix of its own, which the run status marks stale; the table and
  // the charts cover the whole run and follow the results only.
  qcAll: ['qc'],
  qcViewAll: ['qc', 'view'],
  qc: (sample: string | undefined) =>
    (sample === undefined ? ['qc', 'view', 'all'] : ['qc', 'view', 'sample', sample]) as readonly unknown[],
  qcTable: ['qc', 'table'],
  qcCharts: ['qc', 'charts'],
  // The Taxonomy page: one prefix for every chart. A key holds the selection
  // (tagged as the organisms keys are) and the query of the URL's settings,
  // so each combination is its own answer.
  taxonomyAll: ['taxonomy'],
  taxonomy: (sample: string | undefined, query: string) =>
    (sample === undefined ? ['taxonomy', 'all', query] : ['taxonomy', 'sample', sample, query]) as readonly unknown[],
  // The Validation page: one prefix for every validation query. A key holds
  // the selection (tagged as the organisms keys are) and the query of the
  // URL's view settings (cumulative or one batch).
  validationAll: ['validation'],
  validation: (sample: string | undefined, query: string) =>
    (sample === undefined ? ['validation', 'all', query] : ['validation', 'sample', sample, query]) as readonly unknown[],
  // The per-read detail of one BLAST result, under the same prefix so that
  // every event that refetches the page refetches an open detail (V8).
  validationReads: (sample: string, taxid: number, query: string) =>
    ['validation', 'reads', sample, taxid, query] as readonly unknown[],
  // The Genome Coverage section, under the same prefix so that every event
  // that refetches the page refetches it. Its second element is neither
  // 'all' nor 'sample', so the BLAST view's selection prefix never matches it.
  validationCoverage: (sample: string | undefined, query: string) =>
    (sample === undefined ? ['validation', 'coverage', 'all', query] : ['validation', 'coverage', 'sample', sample, query]) as readonly unknown[],
  // The Consensus section, under the same prefix (its empty states follow the
  // run, as the page's diagnosis does); its second element keeps it out of
  // the other selection prefixes.
  validationConsensus: (sample: string | undefined, query: string) =>
    (sample === undefined ? ['validation', 'consensus', 'all', query] : ['validation', 'consensus', 'sample', sample, query]) as readonly unknown[],
  // One coverage result's plots and statistics: a prefix of its own, so that
  // the results, the configuration and the sample list refetch an open detail
  // (V20: a PAF that grows during a run) and the run status does not (it
  // moves no PAF, and a detail is up to about 96 kB).
  // The Configuration page: one prefix for the form of the current version
  // and the saved configurations, which a change of the configuration marks
  // stale. The path checks and the folder listings answer about the
  // filesystem, not the configuration: prefixes of their own, never marked
  // stale by a configuration event.
  configAll: ['config'],
  config: ['config', 'view'],
  configPresets: ['config', 'presets'],
  configPathCheck: (field: string, text: string) => ['config-path-check', field, text] as readonly unknown[],
  configFolders: (path: string | undefined, field: string | undefined, mode: string | undefined = undefined) =>
    ['config-folders', path ?? null, field ?? null, mode ?? null] as readonly unknown[],
  // The Watchlist page: one prefix for every page of it. A key holds the
  // query of the URL's search and page, so each combination is its own answer.
  watchlistAll: ['watchlist'],
  watchlist: (query: string) => ['watchlist', 'page', query] as readonly unknown[],
  // The entries of one watchlist file, under the page's prefix so that a
  // change of the watchlist marks an opened list stale too.
  watchlistListEntries: (listId: string) => ['watchlist', 'list', listId] as readonly unknown[],
  // One lookup's result, under the jobs prefix so that its job's events mark it stale.
  watchlistLookup: (jobId: string) => ['jobs', 'watchlist-lookup', jobId] as const,
  // The Preparation page: one prefix for every page of its genome list. A
  // key holds the query of the URL's list choice and page.
  preparationAll: ['preparation'],
  preparation: (query: string) => ['preparation', 'page', query] as readonly unknown[],
  // The files of the last genome import that wait for a taxid, under the
  // page's prefix so that whatever reads the page again reads them too.
  preparationUnrecognised: ['preparation', 'unrecognised'],
  // The Deployment page's view: a prefix of its own, which a deployment
  // job's end, the run status and the configuration mark stale.
  deploymentAll: ['deployment'],
  deployment: ['deployment', 'view'],
  // Where an export starts and the estimated size for the options: answers
  // about this machine's folders and installation, asked each time the page
  // opens (prefixes of their own, never marked stale by an event).
  deploymentDefaults: ['deployment-defaults'],
  deploymentEstimate: (engine: string, preWarm: boolean) => ['deployment-estimate', engine, preWarm] as readonly unknown[],
  // One deployment job's details (this machine only), read once the job has
  // ended: they do not change after that, so the prefix is its own, outside
  // the jobs prefix that every job event marks stale (each job.progress of
  // any job would read them again).
  deploymentJob: (id: string) => ['deployment-job', id] as const,
  // Whether an organism can be validated now, and what a finished validation
  // said (it does not change after that): prefixes of their own, so that the
  // events that read the Validation page again do not read these.
  validationOffer: ['validation-offer'],
  validationOutcome: (jobId: string) => ['validation-outcome', jobId] as const,
  validationCoverageDetailAll: ['validation-coverage-detail'],
  validationCoverageDetail: (sample: string, taxid: number, query: string) =>
    ['validation-coverage-detail', sample, taxid, query] as readonly unknown[],
} as const

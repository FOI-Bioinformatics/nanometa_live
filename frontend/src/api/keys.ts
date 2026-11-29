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
} as const

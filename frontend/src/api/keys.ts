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
} as const

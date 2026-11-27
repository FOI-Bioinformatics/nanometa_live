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
} as const

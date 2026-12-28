// The way to the Validation page from another page: the outcome of an
// on-demand validation (organisms/ValidationNotices) and the Pathogen Report
// use it, so a result is selected by one rule.

/** A result as the server names it for a link: its row there and the section that lists it. */
export interface LinkedResult {
  method: string | null
  result_key: string
}

/**
 * The target of a link to the Validation page for `sample` (undefined: all
 * samples). With a result, its row of the BLAST section, or of the Genome
 * Coverage section, is selected, and `landing` in the history state makes
 * the page open that section, also when it is the page shown. The search is
 * whole: nothing of the page left behind (an open report) goes with it.
 */
export function toValidation(sample: string | undefined, result: LinkedResult | null, landing?: string) {
  const selected = result === null ? {}
    : result.method === 'minimap2' ? { tab: 'coverage', coverage: result.result_key } : { read: result.result_key }
  return {
    to: '/validation',
    search: { sample, ...selected },
    state: result === null ? undefined : { result: landing ?? result.result_key },
    // The router's types know no search of the page here, as for the state.
  } as { to: '/validation' }
}

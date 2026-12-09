// The job kinds the pages take up and follow, and which pages a job's end
// can change. The kinds are the server's (api/watchlist_jobs.py,
// api/preparation_jobs.py, api/deployment_jobs.py).

/** Every job kind a page takes up from GET /jobs when it opens (useAdoptRunningJobs). */
export const PAGE_JOB_KINDS = ['watchlist_import', 'watchlist_verify', 'watchlist_lookup',
  'preparation', 'genome_download', 'genome_import',
  'bundle_export', 'bundle_verify', 'bundle_import'] as const
export type PageJobKind = (typeof PAGE_JOB_KINDS)[number]

/**
 * The kinds whose end can change the Preparation page or the Watchlist page:
 * a preparation (stage records, mappings, genomes), a genome download or
 * import (the genome counts and lists, and the Watchlist's Genome/BLAST
 * column, F14), a watchlist import or verification (the watchlist, and with
 * it which genomes count), and a bundle import (genomes, mappings, stage
 * records and the watchlist of the bundle). A lookup changes nothing, nor
 * does a report export, a bundle export or verification, or a run's start
 * or stop.
 */
export const PAGE_CHANGING_KINDS: ReadonlySet<string> = new Set<PageJobKind>([
  'watchlist_import', 'watchlist_verify', 'preparation', 'genome_download', 'genome_import', 'bundle_import',
])

/**
 * The kinds whose end can change the Configuration page: a bundle import
 * adopts the bundle's configuration (and offline mode). The configuration
 * service announces it with config.changed as well; this covers a page
 * whose event was missed.
 */
export const CONFIGURATION_CHANGING_KINDS: ReadonlySet<string> = new Set<PageJobKind>(['bundle_import'])

/**
 * The kinds whose end changes the Deployment page: each takes the
 * installation's lock or leaves an import marker, which the page states.
 */
export const DEPLOYMENT_KINDS: ReadonlySet<string> = new Set<PageJobKind>(['bundle_export', 'bundle_verify', 'bundle_import'])

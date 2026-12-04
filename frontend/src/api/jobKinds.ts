// The job kinds the pages take up and follow, and which of them can change
// what the Preparation page and the Watchlist page show. The kinds are the
// server's (api/watchlist_jobs.py, api/preparation_jobs.py).

/** Every job kind a page takes up from GET /jobs when it opens (useAdoptRunningJobs). */
export const PAGE_JOB_KINDS = ['watchlist_import', 'watchlist_verify', 'watchlist_lookup',
  'preparation', 'genome_download', 'genome_import'] as const
export type PageJobKind = (typeof PAGE_JOB_KINDS)[number]

/**
 * The kinds whose end can change the Preparation page or the Watchlist page:
 * a preparation (stage records, mappings, genomes), a genome download or
 * import (the genome counts and lists, and the Watchlist's Genome/BLAST
 * column, F14), a watchlist import or verification (the watchlist, and with
 * it which genomes count). A lookup changes nothing, nor does an export or a
 * run's start or stop.
 */
export const PAGE_CHANGING_KINDS: ReadonlySet<string> = new Set<PageJobKind>([
  'watchlist_import', 'watchlist_verify', 'preparation', 'genome_download', 'genome_import',
])

// The fixed words of the Organisms page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites, so a change of wording on one side is a change on the
// other. Everything the API sends (state titles and messages, notes, the depth
// caveat, the banner, status, threat and rank words, abundance text,
// read-support and validation words) is shown as sent and is not written here.
// Keep one entry per line: the fence reads line by line.

export const WORDS = {
  /** The summary card's heading. */
  // dash: nanometa_live/app/components/organism_components.py
  summaryHeading: 'Organism Analysis Summary',
  // dash: nanometa_live/app/components/organism_components.py
  organismsFound: 'Organisms Found',
  // dash: nanometa_live/app/components/organism_components.py
  sequencesAnalyzed: 'DNA Sequences Analyzed',
  // dash: nanometa_live/app/components/organism_components.py
  sequencesIdentified: 'Sequences Identified',
  // dash: nanometa_live/app/components/organism_components.py
  sequencesIdentifiedTooltip: 'Percentage of DNA sequences that could be matched to a known organism. Higher is better. Values below 50% may indicate database limitations or novel organisms.',
  // dash: nanometa_live/app/components/organism_components.py
  mostAbundant: 'Most Abundant:',
  // dash: nanometa_live/app/components/organism_components.py
  notAvailable: 'N/A',

  /** The watched section's heading and its detected/total badge. */
  // dash: nanometa_live/app/layouts/main_layout.py
  watchedHeading: 'Watched Organisms',
  // dash: nanometa_live/app/tabs/main_tab.py
  watchedCount: (detected: number, total: number) => `${detected}/${total}`,
  // dash: nanometa_live/app/tabs/main_tab.py
  detectedHeading: (n: number) => `Detected (${n})`,
  // dash: nanometa_live/app/tabs/main_tab.py
  notDetectedToggle: (n: number) => `Not Detected (${n})`,

  /** The headings of the other sections of the page (Task 9). */
  // dash: nanometa_live/app/layouts/main_layout.py
  organismResults: 'Organism Results',
  // dash: nanometa_live/app/layouts/main_layout.py
  topOrganisms: 'Top Organisms Found',

  /** The cards. */
  // dash: nanometa_live/app/components/organism_components.py
  ofAllSequences: (text: string) => `${text} of all DNA sequences`,
  // dash: nanometa_live/app/components/organism_components.py
  sequencesIdentifiedAfter: 'DNA sequences identified',
  // dash: nanometa_live/app/components/organism_components.py
  identifiedAt: (rank: string) => `Identified at ${rank} level`,
  // dash: nanometa_live/app/components/organism_components.py
  notDetected: 'Not detected',
  // dash: nanometa_live/app/components/organism_components.py
  notDetectedInSample: 'Not detected in this sample',

  /** The overflow controls and the nouns they name. */
  // dash: nanometa_live/app/tabs/main_tab.py
  showMore: (n: number, noun: string) => `Show ${n} more ${noun}`,
  // dash: nanometa_live/app/tabs/main_tab.py
  showFewer: (noun: string) => `Show fewer ${noun}`,
  // dash: nanometa_live/app/tabs/main_tab.py
  watchedNoun: 'watched organisms',
  // dash: nanometa_live/app/tabs/main_tab.py
  organismsNoun: 'organisms',
}

// The fixed words of the Taxonomy page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites. Everything that depends on the data (the applied
// settings, the presets' levels, the minimum-reads hint, the caption, the
// legend's title and items, the notes, the empty text and each state's
// message) is sent by the API and shown as sent. Keep one entry per line: the
// fence reads line by line.

import type { components } from '../api/schema'

export const WORDS = {
  /** The page's name, as the current interface's tab names it. */
  // dash: nanometa_live/app/app.py
  page: 'Taxonomy',

  /** The heading and the sentence under it. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  heading: 'Organism Classification',
  // dash: nanometa_live/app/layouts/classification_layout.py
  subtitle: 'Shows how detected organisms are related to each other in the tree of life',

  /** The view choice. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  viewSankey: 'Flow View (Sankey)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  viewSunburst: 'Ring View (Sunburst)',

  /** The colour select and its options. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  colorBy: 'Color by:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  colorLineage: 'By lineage (colour-blind safe)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  colorViridis: 'By rank: Viridis',
  // dash: nanometa_live/app/layouts/classification_layout.py
  colorTableau: 'By rank: Tableau',
  // dash: nanometa_live/app/layouts/classification_layout.py
  colorDark: 'By rank: Dark (high contrast)',

  /** The minimum number of reads, its Apply button and its hint. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  minReads: 'Minimum DNA Sequences:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  apply: 'Apply',
  // dash: nanometa_live/app/layouts/classification_layout.py
  minReadsHint: 'Hide organisms with fewer sequences than this value',

  /** Organisms per level, its options and its hint. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa: 'Organisms Per Level:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa5: '5 organisms',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa10: '10 organisms (default)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa15: '15 organisms',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa20: '20 organisms',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa30: '30 organisms',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxa50: '50 organisms',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxaAll: 'All (no limit)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  maxTaxaHint: 'Limit organisms shown at each classification level',

  /** The chart height, its options and its hint. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  height: 'Chart Height:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  heightAuto: 'Auto (adaptive)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  height600: 'Small (600px)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  height800: 'Medium (800px)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  height1000: 'Large (1000px)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  height1200: 'X-Large (1200px)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  height1500: 'XX-Large (1500px)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  height2000: 'Full Page (2000px)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  heightHint: 'Auto adjusts based on number of taxa',

  /** The advanced settings, closed at first. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  advanced: 'Advanced Settings (Domain filters, taxonomy levels)',

  /** The domains, their options and their hint. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  domains: 'Show Life Domains:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  domainBacteria: 'Bacteria (most common)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  domainArchaea: 'Archaea (rare microbes)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  domainEukaryota: 'Eukaryota (complex cells)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  domainViruses: 'Viruses',
  // dash: nanometa_live/app/layouts/classification_layout.py
  domainsHint: 'Select which major life groups to display',

  /** The levels: their heading, the presets and the individual levels. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelsHeading: 'Classification Levels to Show:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetViews: 'Preset Views:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetStandard: 'Standard (Phylum to Species)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetOverview: 'Overview (Domain, Kingdom, Phylum, Class)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetSpeciesFocus: 'Species Focus (Family, Genus, Species)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetClinical: 'Clinical (Family to Species)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetFull: 'Full Taxonomy (all 8 levels)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetSubspeciesFocus: 'Subspecies Focus (Genus to Subspecies)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetCustom: 'Custom (select levels below)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  presetHint: 'Standard: general analysis. Overview: broad community structure. Species Focus / Clinical: identification to species level.',
  // dash: nanometa_live/app/layouts/classification_layout.py
  individualLevels: 'Individual Levels:',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelD: 'Domain (broadest)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelK: 'Kingdom',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelP: 'Phylum (major group)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelC: 'Class',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelO: 'Order',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelF: 'Family',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelG: 'Genus (closely related)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelS: 'Species (most specific)',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelS1: 'Subspecies / strain',
  // dash: nanometa_live/app/layouts/classification_layout.py
  levelsHint: 'Select \'Custom\' preset to freely choose levels. At least 2 levels are needed for Sankey diagrams.',

  /** The chart as one HTML file (plan 4c): the button beside the controls. */
  // dash: nanometa_live/app/layouts/classification_layout.py
  export: 'Export',

  /** The chart's title, which Dash draws inside the figure. */
  // dash: nanometa_live/app/tabs/classification_helpers.py
  chartTitle: 'How the reads are classified',

  /** The help section, closed at first, for the selected view. */
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpTitle: 'How to Read This Visualization',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpSankey: 'Reading the Sankey Diagram',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpLeftLabel: 'Left side:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpLeft: 'Broad classification categories (Domain, Class)',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpRightLabel: 'Right side:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpRight: 'Specific organisms (Genus, Species)',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpFlowLabel: 'Flow width:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpFlow: 'Number of DNA sequences - wider = more abundant',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpPathsLabel: 'Follow paths:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpPaths: 'Trace classification from general to specific',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpSankeyBest: 'Best for understanding how the analysis classified your sequences step-by-step.',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpSunburst: 'Reading the Sunburst Chart',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpCenterLabel: 'Center:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpCenter: 'Broadest categories (Domain)',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpRingsLabel: 'Outer rings:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpRings: 'More specific classifications (toward Species)',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpSliceLabel: 'Slice size:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpSlice: 'Proportion of DNA sequences - larger = more abundant',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpClickLabel: 'Click slices:',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpClick: 'Zoom in to explore sub-categories',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpSunburstBest: 'Best for seeing overall community structure and relative abundances at a glance.',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpTips: 'Tips',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpTipMinimum: 'Increase \'Minimum DNA Sequences\' to focus on abundant organisms',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpTipViews: 'Try both views for different perspectives on the same data',
  // dash: nanometa_live/app/tabs/classification_tab.py
  helpTipExport: 'Use the Export button to save for reports',
}

export const OWN_WORDS = {
  // The error of the request this page makes; Dash makes no such request.
  taxonomyError: 'The classification chart could not be loaded.',
  // Shown when the server sends no sentence with its 404.
  unknownSample: 'No such sample in the current results.',
  // The server answers 404 for a sample it does not hold; the way back.
  showAllSamples: 'Show All Samples',
  // The mark on the previous chart while the chart of new settings is
  // requested; Dash shows a spinner in its place.
  updating: 'Updating',
  // Apply refuses a minimum that is not a positive whole number; Dash's
  // number input refuses it in the browser without a word.
  minReadsNotWhole: 'Enter a whole number of 1 or more, in digits only.',
  // The server reads at most nine digits; a longer number is refused.
  minReadsTooLong: 'Enter a number of at most 9 digits.',
  // The accessible name of the view choice, which Dash draws without a label.
  viewChoice: 'Chart type',
  // While the chart of new settings is requested, the file would be of the
  // settings chosen, not of the chart shown; Dash has no such state.
  exportWhileUpdating: 'Updating: the export follows the chart once it has loaded.',
}

type Settings = components['schemas']['TaxonomySettingsView']

/** The view choice, in the order of the current interface. */
export const VIEW_OPTIONS: readonly { value: Settings['view']; label: string }[] = [
  { value: 'sankey', label: WORDS.viewSankey },
  { value: 'sunburst', label: WORDS.viewSunburst },
]

/** The colour options, in the order of the current interface. */
export const COLOR_OPTIONS: readonly { value: Settings['color']; label: string }[] = [
  { value: 'lineage', label: WORDS.colorLineage },
  { value: 'viridis', label: WORDS.colorViridis },
  { value: 'tableau', label: WORDS.colorTableau },
  { value: 'dark', label: WORDS.colorDark },
]

/** The cap's options; 0 is no cap. */
export const MAX_TAXA_OPTIONS: readonly { value: Settings['max_taxa']; label: string }[] = [
  { value: 5, label: WORDS.maxTaxa5 },
  { value: 10, label: WORDS.maxTaxa10 },
  { value: 15, label: WORDS.maxTaxa15 },
  { value: 20, label: WORDS.maxTaxa20 },
  { value: 30, label: WORDS.maxTaxa30 },
  { value: 50, label: WORDS.maxTaxa50 },
  { value: 0, label: WORDS.maxTaxaAll },
]

export const HEIGHT_OPTIONS: readonly { value: Settings['height']; label: string }[] = [
  { value: 'auto', label: WORDS.heightAuto },
  { value: '600', label: WORDS.height600 },
  { value: '800', label: WORDS.height800 },
  { value: '1000', label: WORDS.height1000 },
  { value: '1200', label: WORDS.height1200 },
  { value: '1500', label: WORDS.height1500 },
  { value: '2000', label: WORDS.height2000 },
]

export const DOMAIN_OPTIONS: readonly { value: Settings['domains'][number]; label: string }[] = [
  { value: 'Bacteria', label: WORDS.domainBacteria },
  { value: 'Archaea', label: WORDS.domainArchaea },
  { value: 'Eukaryota', label: WORDS.domainEukaryota },
  { value: 'Viruses', label: WORDS.domainViruses },
]

/** The presets' labels, in the order of the current interface; which presets exist comes from the response. */
export const PRESET_LABELS: readonly { value: Settings['preset']; label: string }[] = [
  { value: 'standard', label: WORDS.presetStandard },
  { value: 'overview', label: WORDS.presetOverview },
  { value: 'species_focus', label: WORDS.presetSpeciesFocus },
  { value: 'clinical', label: WORDS.presetClinical },
  { value: 'full', label: WORDS.presetFull },
  { value: 'subspecies_focus', label: WORDS.presetSubspeciesFocus },
  { value: 'custom', label: WORDS.presetCustom },
]

/** The levels, broadest first. */
export const LEVEL_OPTIONS: readonly { value: Settings['levels'][number]; label: string }[] = [
  { value: 'D', label: WORDS.levelD },
  { value: 'K', label: WORDS.levelK },
  { value: 'P', label: WORDS.levelP },
  { value: 'C', label: WORDS.levelC },
  { value: 'O', label: WORDS.levelO },
  { value: 'F', label: WORDS.levelF },
  { value: 'G', label: WORDS.levelG },
  { value: 'S', label: WORDS.levelS },
  { value: 'S1', label: WORDS.levelS1 },
]

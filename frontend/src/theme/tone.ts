import {
  IconAlertOctagon,
  IconAlertTriangle,
  IconBan,
  IconBug,
  IconChartBar,
  IconCircleCheck,
  IconCircleDashed,
  IconCircleMinus,
  IconClock,
  IconDatabaseExclamation,
  IconEye,
  IconFolderX,
  IconGauge,
  IconHelpCircle,
  IconHourglass,
  IconInfoCircle,
  IconRepeat,
  IconSettingsExclamation,
  IconShieldCheck,
  IconShieldExclamation,
  IconShieldOff,
  IconShieldQuestion,
  IconShieldX,
  IconStar,
  type Icon,
} from '@tabler/icons-react'

import type { components } from '../api/schema'

export type Tone = components['schemas']['VerdictView']['tone']
type HeaderColor = components['schemas']['HeaderStatusView']['color']

// The colours are CSS variables defined from tokens.ts for the active theme
// (see theme/theme.ts), so one call serves light and dark.
const v = (tone: Tone, part: 'bg' | 'border' | 'fg') => `var(--nm-tone-${tone}-${part})`

const ICONS: Record<Tone, Icon> = {
  danger: IconAlertOctagon,
  caution: IconAlertTriangle,
  ok: IconCircleCheck,
  info: IconInfoCircle,
  neutral: IconCircleDashed,
}

// A short generic word beside the icon. It names the tone, never the run or
// the verdict, which carries its own title elsewhere.
const WORDS: Record<Tone, string> = {
  danger: 'Action',
  caution: 'Caution',
  ok: 'Clear',
  info: 'Info',
  neutral: 'Inactive',
}

export function toneStyle(tone: Tone): { bg: string; border: string; fg: string; Icon: Icon; word: string } {
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon: ICONS[tone], word: WORDS[tone] }
}

// A foreground colour for the run-status dot and the text beside it. These
// have their own tokens because a tone border is a boundary colour (3:1), not
// a text colour (4.5:1).
export function headerColor(c: HeaderColor): string {
  return `var(--nm-header-${c})`
}

type RunColor = components['schemas']['RunStateView']['color']

// The run-state badge borrows the tone tokens. Red and green stay reserved
// (a detection, an earned ALL CLEAR), so a run that is going is info, a stop
// or a failure is a caution, and an idle or finished run is neutral; the
// word beside the colour, run.run_state as sent, tells them apart.
const RUN_TONES: Record<RunColor, Exclude<Tone, 'danger' | 'ok'>> = {
  success: 'info',
  danger: 'caution',
  warning: 'caution',
  info: 'neutral',
  secondary: 'neutral',
}

export function runColor(c: RunColor): { bg: string; border: string; fg: string } {
  const tone = RUN_TONES[c]
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg') }
}

type ReadinessLevel = components['schemas']['ReadinessBadgeView']['level']

// The readiness badge's colour and icon, from the level Python sends
// (badge.level). Ready is info, not green: green is reserved for an earned
// ALL CLEAR. Blocking and warning are cautions; the other three neutral.
const READINESS: Record<ReadinessLevel, { tone: Exclude<Tone, 'danger' | 'ok'>; Icon: Icon }> = {
  ready: { tone: 'info', Icon: IconCircleCheck },
  blocking: { tone: 'caution', Icon: IconAlertTriangle },
  warning: { tone: 'caution', Icon: IconAlertTriangle },
  unknown: { tone: 'neutral', Icon: IconHelpCircle },
  unconfigured: { tone: 'neutral', Icon: IconCircleDashed },
  checking: { tone: 'neutral', Icon: IconHourglass },
}

export function readinessStyle(level: ReadinessLevel): { bg: string; border: string; fg: string; Icon: Icon } {
  const { tone, Icon } = READINESS[level]
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}

type ValidationTone = Exclude<Tone, 'danger' | 'ok'>

// The validation badge's colour and icon, from the summary's status as sent
// (its words come from Python: validation.label). A confirmed validation is
// info, not green, and a result that did not confirm is a caution, not red:
// both colours are reserved. Statuses mirror the Dash badge's appearance
// table (_VALIDATION_BADGE_STYLES, app/components/pathogen_alert.py); one
// this table does not know is neutral, with a question icon.
const VALIDATION: Record<string, { tone: ValidationTone; Icon: Icon }> = {
  confirmed: { tone: 'info', Icon: IconShieldCheck },
  validated: { tone: 'info', Icon: IconShieldCheck },
  partial: { tone: 'caution', Icon: IconShieldExclamation },
  uncertain: { tone: 'caution', Icon: IconShieldExclamation },
  low: { tone: 'caution', Icon: IconShieldX },
  failed: { tone: 'caution', Icon: IconShieldOff },
  pending: { tone: 'neutral', Icon: IconHourglass },
  // The Organisms page's badge levels (ValidationBadgeView.level): the page
  // words them, the colour is the same as the status of the same meaning.
  no_data: { tone: 'neutral', Icon: IconShieldQuestion },
}

export function validationStyle(status: string): { tone: ValidationTone; bg: string; border: string; fg: string; Icon: Icon } {
  const { tone, Icon } = VALIDATION[status] ?? { tone: 'neutral', Icon: IconShieldQuestion }
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}

type AlertTier = components['schemas']['AlertCardView']['tier']

// An alert card's colour family and icon, from the tier Python sends. Red is
// for watched organisms above threshold, so critical and high cards are the
// danger family; a watched-tier card is a caution. The tier word beside the
// icon tells critical from high (see dashboard/words.ts); a critical card is
// also filled with its tone, the others sit on the surface with a tone edge.
const TIERS: Record<AlertTier, { tone: 'danger' | 'caution'; Icon: Icon; filled: boolean }> = {
  critical: { tone: 'danger', Icon: IconAlertOctagon, filled: true },
  high: { tone: 'danger', Icon: IconAlertTriangle, filled: false },
  watched: { tone: 'caution', Icon: IconEye, filled: false },
}

export function alertTierStyle(tier: AlertTier):
  { tone: 'danger' | 'caution'; bg: string; border: string; fg: string; Icon: Icon; filled: boolean } {
  const { tone, Icon, filled } = TIERS[tier]
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon, filled }
}

type ReadSupport = components['schemas']['OrganismRowView']['read_support']

// A read-support level's colour and icon. The level counts reads only and
// does not confirm an identification, so none of the four is green or red:
// high and moderate and none are neutral, low is a caution; the word beside
// the icon (read_support_labels, as sent) and the icon tell them apart.
const READ_SUPPORT: Record<ReadSupport, { tone: 'neutral' | 'caution'; Icon: Icon }> = {
  high: { tone: 'neutral', Icon: IconCircleCheck },
  moderate: { tone: 'neutral', Icon: IconCircleMinus },
  low: { tone: 'caution', Icon: IconAlertTriangle },
  none: { tone: 'neutral', Icon: IconCircleDashed },
}

export function readSupportStyle(level: ReadSupport):
  { tone: 'neutral' | 'caution'; bg: string; border: string; fg: string; Icon: Icon } {
  const { tone, Icon } = READ_SUPPORT[level]
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}

type Styled<T extends Tone> = { tone: T; bg: string; border: string; fg: string; Icon: Icon }
type Plain = Exclude<Tone, 'danger' | 'ok'>

function styled<T extends Tone>(tone: T, Icon: Icon): Styled<T> {
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}

type QualityLevel = components['schemas']['QualityCardView']['level']

// The Sample Quality card's colour and icon, from the level Python sends. A
// quality grade is told by its word and icon, never by green or red: the
// measured levels are plain except Poor, a caution, as are no reads and a
// failed read; a level not yet measured is plain.
const QUALITY: Record<QualityLevel, { tone: Plain; Icon: Icon }> = {
  excellent: { tone: 'neutral', Icon: IconStar },
  good: { tone: 'neutral', Icon: IconCircleCheck },
  fair: { tone: 'neutral', Icon: IconCircleMinus },
  poor: { tone: 'caution', Icon: IconAlertTriangle },
  pending: { tone: 'neutral', Icon: IconHourglass },
  no_reads: { tone: 'caution', Icon: IconBan },
  error: { tone: 'caution', Icon: IconAlertTriangle },
}

export function qualityStyle(level: QualityLevel): Styled<Plain> {
  const { tone, Icon } = QUALITY[level]
  return styled(tone, Icon)
}

type DashboardState = components['schemas']['DashboardViewModel']['state']

// The tiles' state line, as the Organisms page draws the same states: not
// measured and a failed read are cautions; a sample without output and no
// results at all are plain.
const DASHBOARD_STATE: Record<Exclude<DashboardState, 'ok'>, { tone: Plain; Icon: Icon }> = {
  no_results: { tone: 'neutral', Icon: IconCircleDashed },
  no_output: { tone: 'neutral', Icon: IconCircleDashed },
  not_measured: { tone: 'caution', Icon: IconHourglass },
  error: { tone: 'caution', Icon: IconAlertTriangle },
}

export function dashboardStateStyle(state: Exclude<DashboardState, 'ok'>): Styled<Plain> {
  const { tone, Icon } = DASHBOARD_STATE[state]
  return styled(tone, Icon)
}

type SampleStatus = components['schemas']['SampleTableRowView']['status']
type SampleGrade = components['schemas']['SampleTableRowView']['grade']

// The sample table's Status and Sample Quality columns, from the values
// Python sends. Dash colours Complete green and Issue Detected red; here both
// are told by word and icon: complete and a good or fair grade are plain,
// processing is info, and the rest are cautions.
const SAMPLE_STATUS: Record<SampleStatus, { tone: Plain; Icon: Icon }> = {
  processing: { tone: 'info', Icon: IconHourglass },
  no_reads: { tone: 'caution', Icon: IconBan },
  complete: { tone: 'neutral', Icon: IconCircleCheck },
  needs_review: { tone: 'caution', Icon: IconEye },
  issue: { tone: 'caution', Icon: IconAlertTriangle },
  error: { tone: 'caution', Icon: IconAlertOctagon },
}

const SAMPLE_GRADE: Record<SampleGrade, { tone: Plain; Icon: Icon }> = {
  pending: { tone: 'neutral', Icon: IconHourglass },
  no_reads: { tone: 'caution', Icon: IconBan },
  good: { tone: 'neutral', Icon: IconCircleCheck },
  fair: { tone: 'neutral', Icon: IconCircleMinus },
  poor: { tone: 'caution', Icon: IconAlertTriangle },
  error: { tone: 'caution', Icon: IconAlertOctagon },
}

export function sampleStatusStyle(status: SampleStatus): Styled<Plain> {
  const { tone, Icon } = SAMPLE_STATUS[status]
  return styled(tone, Icon)
}

export function sampleGradeStyle(grade: SampleGrade): Styled<Plain> {
  const { tone, Icon } = SAMPLE_GRADE[grade]
  return styled(tone, Icon)
}

type NoticeLevel = components['schemas']['NoticeView']['level']

// A general alert's colour and icon, from its level and kind as sent. Red is
// for watched organisms, so only a critical notice of the pathogen kind is
// danger; any other critical notice, and every warning, is a caution. Info
// is info, and success is plain: green is reserved for an earned ALL CLEAR.
const NOTICE: Record<NoticeLevel, { tone: Plain; Icon: Icon }> = {
  critical: { tone: 'caution', Icon: IconAlertOctagon },
  warning: { tone: 'caution', Icon: IconAlertTriangle },
  info: { tone: 'info', Icon: IconInfoCircle },
  success: { tone: 'neutral', Icon: IconCircleCheck },
}

export const PATHOGEN_NOTICE_KIND = 'pathogen'

export function noticeStyle(kind: string, level: NoticeLevel): Styled<Tone> {
  if (kind === PATHOGEN_NOTICE_KIND && level === 'critical') return styled('danger', IconAlertOctagon)
  const { tone, Icon } = NOTICE[level]
  return styled(tone, Icon)
}

type ThroughputState = components['schemas']['ThroughputViewModel']['state']

// The throughput tile: idle and normal are plain (the rates say how fast),
// a stall is a caution.
const THROUGHPUT: Record<ThroughputState, { tone: Plain; Icon: Icon }> = {
  idle: { tone: 'neutral', Icon: IconGauge },
  normal: { tone: 'neutral', Icon: IconGauge },
  stalled: { tone: 'caution', Icon: IconAlertTriangle },
}

export function throughputStyle(state: ThroughputState): Styled<Plain> {
  const { tone, Icon } = THROUGHPUT[state]
  return styled(tone, Icon)
}

/** The icons of the Dashboard's two figure tiles and its freshness badge. */
export const TILE_ICONS = { sequences: IconChartBar, organisms: IconBug, updated: IconClock } as const

type ReportTone = components['schemas']['PathogenReportView']['tone']

// The Pathogen Report's threat banner and action alert, from the tone Python
// decides (viewmodels/pathogen_report.py): alarm, a watched entry at or above
// its alert threshold, is the only red; warning, a watched entry detected
// below it, is a caution; neutral is everything else, whatever the threat
// level, which the label beside the icon states in words.
const REPORT_TONES: Record<ReportTone, Exclude<Tone, 'ok' | 'info'>> = {
  alarm: 'danger',
  warning: 'caution',
  neutral: 'neutral',
}

export function reportToneStyle(tone: ReportTone): Styled<Exclude<Tone, 'ok' | 'info'>> {
  const t = REPORT_TONES[tone]
  return styled(t, toneStyle(t).Icon)
}

// The Reports page's assembly card, from the state Python sends
// (viewmodels/assembly.py AssemblyView.state). Dash draws a failed assembly
// red; here a failure and a decline are cautions and are told apart by their
// title and icon: red is reserved for ACTION REQUIRED and watched organisms.
// Off, unknown and produced are plain, awaiting is info; a state this table
// does not know is plain, with a question icon.
const ASSEMBLY_STATES: Record<string, { tone: Plain; Icon: Icon }> = {
  off: { tone: 'neutral', Icon: IconCircleDashed },
  unknown: { tone: 'neutral', Icon: IconHelpCircle },
  awaiting: { tone: 'info', Icon: IconHourglass },
  failed: { tone: 'caution', Icon: IconAlertOctagon },
  declined: { tone: 'caution', Icon: IconCircleMinus },
  produced: { tone: 'neutral', Icon: IconCircleCheck },
}

export function assemblyStateStyle(state: string): Styled<Plain> {
  const { tone, Icon } = ASSEMBLY_STATES[state] ?? { tone: 'neutral', Icon: IconHelpCircle }
  return styled(tone, Icon)
}

type QcState = Exclude<components['schemas']['QcViewModel']['state'], 'ok'>

// The Quality Control page's state notice (a view that is not "ok"), as the
// Organisms page and the Dashboard draw the same states: not measured and a
// failed read are cautions; no results and a sample without output are
// plain.
const QC_STATES: Record<QcState, { tone: Plain; Icon: Icon }> = {
  no_results: { tone: 'neutral', Icon: IconCircleDashed },
  no_output: { tone: 'neutral', Icon: IconCircleDashed },
  not_measured: { tone: 'caution', Icon: IconHourglass },
  error: { tone: 'caution', Icon: IconAlertTriangle },
}

export function qcStateStyle(state: QcState): Styled<Plain> {
  const { tone, Icon } = QC_STATES[state]
  return styled(tone, Icon)
}

type QcSectionState = components['schemas']['QcTableView']['state']

// The state notice of the Sample Breakdown and of the processing charts (a
// table or chart set that holds nothing to draw): no results and nothing
// processed yet are plain, a failed build is a caution.
const QC_SECTION_STATES: Record<QcSectionState, { tone: Plain; Icon: Icon }> = {
  ok: { tone: 'neutral', Icon: IconCircleDashed },
  no_results: { tone: 'neutral', Icon: IconCircleDashed },
  empty: { tone: 'neutral', Icon: IconCircleDashed },
  error: { tone: 'caution', Icon: IconAlertTriangle },
}

export function qcSectionStateStyle(state: QcSectionState): Styled<Plain> {
  const { tone, Icon } = QC_SECTION_STATES[state]
  return styled(tone, Icon)
}

// A live-performance alert's badge, from the level the pipeline wrote. Dash
// colours an error red; it is a caution here (red is reserved), told from a
// warning by its word and icon. Info is info; any other level is plain.
const PERF_LEVELS: Record<string, { tone: Plain; Icon: Icon }> = {
  error: { tone: 'caution', Icon: IconAlertOctagon },
  warning: { tone: 'caution', Icon: IconAlertTriangle },
  info: { tone: 'info', Icon: IconInfoCircle },
}

export function perfAlertStyle(level: string): Styled<Plain> {
  const { tone, Icon } = PERF_LEVELS[level] ?? { tone: 'neutral', Icon: IconCircleDashed }
  return styled(tone, Icon)
}

type QcLevel = components['schemas']['QcBandedView']['level']

// A Quality Control band's colour and icon, from the level Python sends; the
// band word beside it is the API's label. A band is told by its word and
// icon, never by green or red: good and fair are plain, poor is a caution,
// and a value not measured is a caution with the hourglass.
const QC_LEVEL: Record<QcLevel, { tone: Plain; Icon: Icon }> = {
  good: { tone: 'neutral', Icon: IconCircleCheck },
  fair: { tone: 'neutral', Icon: IconCircleMinus },
  poor: { tone: 'caution', Icon: IconAlertTriangle },
  not_measured: { tone: 'caution', Icon: IconHourglass },
}

export function qcLevelStyle(level: QcLevel): Styled<Plain> {
  const { tone, Icon } = QC_LEVEL[level]
  return styled(tone, Icon)
}

type QcStatus = components['schemas']['QcTableRowView']['status']

// A Sample Breakdown status's colour and icon, from the code Python sends; the
// word beside it is the API's label. Dash colours Complete green and Issue
// red; here Complete is plain and Review, Issue and No Data are cautions, each
// told apart by its word and icon.
const QC_STATUS: Record<QcStatus, { tone: Plain; Icon: Icon }> = {
  complete: { tone: 'neutral', Icon: IconCircleCheck },
  review: { tone: 'caution', Icon: IconEye },
  issue: { tone: 'caution', Icon: IconAlertTriangle },
  no_data: { tone: 'caution', Icon: IconBan },
}

export function qcStatusStyle(status: QcStatus): Styled<Plain> {
  const { tone, Icon } = QC_STATUS[status]
  return styled(tone, Icon)
}

type QcGuidanceTone = Exclude<components['schemas']['QcGuidanceView']['tone'], 'none'>

// The QC guidance banner's colour and icon, from its tone as sent. Its lead
// words ("Action needed", "Review recommended", "Data quality looks good")
// say which it is; neither is red or green, and the action icon is not the
// verdict's octagon, so the banner cannot be read as the verdict.
const QC_GUIDANCE: Record<QcGuidanceTone, { tone: Plain; Icon: Icon }> = {
  good: { tone: 'neutral', Icon: IconCircleCheck },
  review: { tone: 'caution', Icon: IconEye },
  action: { tone: 'caution', Icon: IconAlertTriangle },
}

export function qcGuidanceStyle(tone: QcGuidanceTone): Styled<Plain> {
  const { tone: t, Icon } = QC_GUIDANCE[tone]
  return styled(t, Icon)
}

type ValidationStatus = components['schemas']['ValidationRowView']['status']

// A Validation result's colour and icon, from the status Python sends; the
// badge word beside it is the API's (row.badge). Dash colours Confirmed
// green, Low Confidence red and Failed dark (plan 3e ruling 4); here green is
// reserved for an earned ALL CLEAR, and a confirmed select agent is not
// reassuring. Confirmed is neutral and drawn strong (a heavier badge and
// border, its word and a shield with a check); Partial, Low Confidence and
// Failed are cautions told apart by word and icon; No Data is neutral.
const VALIDATION_STATUS: Record<ValidationStatus, { tone: Plain; Icon: Icon; strong: boolean }> = {
  confirmed: { tone: 'neutral', Icon: IconShieldCheck, strong: true },
  partial: { tone: 'caution', Icon: IconShieldExclamation, strong: false },
  low: { tone: 'caution', Icon: IconShieldX, strong: false },
  failed: { tone: 'caution', Icon: IconShieldOff, strong: false },
  no_data: { tone: 'neutral', Icon: IconShieldQuestion, strong: false },
}

export function validationStatusStyle(status: ValidationStatus): Styled<Plain> & { strong: boolean } {
  const { tone, Icon, strong } = VALIDATION_STATUS[status]
  return { ...styled(tone, Icon), strong }
}

type ValidationDiagnosis = components['schemas']['ValidationDiagnosisView']

// A Validation diagnosis (why there are no results), from the severity and
// code Python sends; the title, headline and detail are the API's. Dash
// draws the severity as a Bootstrap alert colour: secondary is plain, info
// is info and warning a caution; none is red or green. The icon follows the
// code, as Dash's empty-state panel chooses it (_EMPTY_STATE_VIEW).
const DIAGNOSIS_TONES: Record<ValidationDiagnosis['severity'], Plain> = {
  secondary: 'neutral',
  info: 'info',
  warning: 'caution',
}

const DIAGNOSIS_ICONS: Record<ValidationDiagnosis['code'], Icon> = {
  no_config: IconSettingsExclamation,
  disabled: IconShieldOff,
  no_results_viz: IconShieldOff,
  no_results_dir: IconFolderX,
  no_species: IconShieldOff,
  missing_dbs: IconDatabaseExclamation,
  running_realtime: IconHourglass,
  running_batch: IconHourglass,
  waiting: IconHourglass,
}

export function validationDiagnosisStyle(code: ValidationDiagnosis['code'], severity: ValidationDiagnosis['severity']): Styled<Plain> {
  return styled(DIAGNOSIS_TONES[severity], DIAGNOSIS_ICONS[code])
}

type ValidationBlastState = Exclude<components['schemas']['ValidationViewModel']['blast_state'], 'results'>

// The BLAST section's state when it holds no BLAST result (BLAST Not Run, No
// BLAST Results, a sample without results): plain. Dash draws a shield with
// a check here; it is the Confirmed icon on this page, so these states take
// the information icon instead.
const VALIDATION_BLAST_STATES: Record<ValidationBlastState, { tone: Plain; Icon: Icon }> = {
  not_run: { tone: 'neutral', Icon: IconInfoCircle },
  none: { tone: 'neutral', Icon: IconInfoCircle },
  sample_without_results: { tone: 'neutral', Icon: IconInfoCircle },
}

export function validationBlastStateStyle(state: ValidationBlastState): Styled<Plain> {
  const { tone, Icon } = VALIDATION_BLAST_STATES[state]
  return styled(tone, Icon)
}

type ValidationCoverageState = Exclude<components['schemas']['ValidationCoverageSectionView']['coverage_state'], 'results'>

// The Genome Coverage section's state when it holds no coverage result
// (Coverage Not Run, No Coverage Confirmed, a sample without results, no
// coverage data): plain, with the information icon, as the BLAST states.
const VALIDATION_COVERAGE_STATES: Record<ValidationCoverageState, { tone: Plain; Icon: Icon }> = {
  not_run: { tone: 'neutral', Icon: IconInfoCircle },
  none_confirmed: { tone: 'neutral', Icon: IconInfoCircle },
  sample_without_results: { tone: 'neutral', Icon: IconInfoCircle },
  none: { tone: 'neutral', Icon: IconInfoCircle },
}

export function validationCoverageStateStyle(state: ValidationCoverageState): Styled<Plain> {
  const { tone, Icon } = VALIDATION_COVERAGE_STATES[state]
  return styled(tone, Icon)
}

type ConfidenceLevel = components['schemas']['ValidationReadsViewModel']['confidence_level']

// The per-read classification confidence, from the level Python sends (its
// word is the API's, confidence_level_text). Dash draws high green, moderate
// amber and low red (plan 3e ruling 4, VAL-102); here high is neutral and
// drawn strong, moderate and low are cautions told apart by word and icon,
// and no call is plain.
const VALIDATION_CONFIDENCE: Record<ConfidenceLevel, { tone: Plain; Icon: Icon; strong: boolean }> = {
  high: { tone: 'neutral', Icon: IconShieldCheck, strong: true },
  moderate: { tone: 'caution', Icon: IconShieldExclamation, strong: false },
  low: { tone: 'caution', Icon: IconShieldX, strong: false },
  '': { tone: 'neutral', Icon: IconShieldQuestion, strong: false },
}

export function validationConfidenceStyle(level: ConfidenceLevel): Styled<Plain> & { strong: boolean } {
  const { tone, Icon, strong } = VALIDATION_CONFIDENCE[level]
  return { ...styled(tone, Icon), strong }
}

type CoverageInterpretation = components['schemas']['ValidationCoverageDetailView']['interpretation_level']

// The interpretation of a coverage result's statistics, from the level
// Python sends (its sentence is the API's). Dash draws good coverage green
// and low or sparse coverage red (plan 3f ruling 3): here good coverage is
// neutral with a check, and partial, low and no coverage are cautions told
// apart by their sentence.
const COVERAGE_INTERPRETATION: Record<CoverageInterpretation, { tone: Plain; Icon: Icon }> = {
  good: { tone: 'neutral', Icon: IconCircleCheck },
  partial: { tone: 'caution', Icon: IconAlertTriangle },
  low: { tone: 'caution', Icon: IconAlertTriangle },
  none: { tone: 'caution', Icon: IconInfoCircle },
}

export function coverageInterpretationStyle(level: CoverageInterpretation): Styled<Plain> {
  const { tone, Icon } = COVERAGE_INTERPRETATION[level]
  return styled(tone, Icon)
}

type ConsensusLevel = components['schemas']['ValidationConsensusBadgeView']['level']

// A consensus statistic's level (V19): a caution (more than 10% of the
// consensus masked N) is amber with an icon and the API's sentence; Dash
// computed a warning colour and did not apply it.
const CONSENSUS_LEVEL: Record<ConsensusLevel, { tone: Plain; Icon: Icon | null }> = {
  neutral: { tone: 'neutral', Icon: null },
  caution: { tone: 'caution', Icon: IconAlertTriangle },
}

export function consensusLevelStyle(level: ConsensusLevel): Omit<Styled<Plain>, 'Icon'> & { Icon: Icon | null } {
  const { tone, Icon } = CONSENSUS_LEVEL[level]
  return { ...styled(tone, IconInfoCircle), Icon }
}

type ConsensusState = Exclude<components['schemas']['ValidationConsensusViewModel']['consensus_state'], 'results'>

// The Consensus section's state when it holds no row (no consensus
// generated, a sample without one, no results): plain, with the
// information icon, as the coverage states.
const CONSENSUS_STATES: Record<ConsensusState, { tone: Plain; Icon: Icon }> = {
  not_generated: { tone: 'neutral', Icon: IconInfoCircle },
  sample_without_results: { tone: 'neutral', Icon: IconInfoCircle },
  none: { tone: 'neutral', Icon: IconInfoCircle },
}

export function validationConsensusStateStyle(state: ConsensusState): Styled<Plain> {
  const { tone, Icon } = CONSENSUS_STATES[state]
  return styled(tone, Icon)
}

// The run control's notices and the collision dialog's sections, from the
// level Python sends (RefusalView.level, CollisionSectionView.level: danger,
// warning or info, Dash's toast and alert colours). Red is reserved for
// ACTION REQUIRED and watched organisms, so danger and warning are both
// cautions, told apart by their icon and by the title or heading beside it;
// info is info. A level this table does not know is a caution, so that a
// refusal is never drawn as plain.
const RUN_LEVELS: Record<string, { tone: Plain; Icon: Icon }> = {
  danger: { tone: 'caution', Icon: IconAlertOctagon },
  warning: { tone: 'caution', Icon: IconAlertTriangle },
  info: { tone: 'info', Icon: IconInfoCircle },
}

export function runLevelStyle(level: string): Styled<Plain> {
  const { tone, Icon } = RUN_LEVELS[level] ?? { tone: 'caution', Icon: IconAlertTriangle }
  return styled(tone, Icon)
}

// A job of the run control: one that has not ended is info with the
// hourglass; one that ended is plain (green is reserved for an earned ALL
// CLEAR) or, when it failed, a caution. The collision dialog's notice that
// its description was replaced is info with the repeat icon.
export const JOB_STYLES = {
  running: styled('info', IconHourglass),
  done: styled('neutral', IconCircleCheck),
  failed: styled('caution', IconAlertOctagon),
  described_again: styled('info', IconRepeat),
} as const

// The Configuration page: a field's feedback (ok, info, warning, danger) and
// the notice of a change (success, info, warning, danger). Green is reserved
// for an earned ALL CLEAR and red for ACTION REQUIRED, so an accepted change
// and a folder found are plain, and warning and danger are cautions told
// apart by their icon, as the run control's refusals are.
export function configLevelStyle(level: string): Styled<Plain> {
  if (level === 'ok' || level === 'success') return styled('neutral', IconCircleCheck)
  return runLevelStyle(level)
}

type PrepLevel = components['schemas']['PrepStageRecordView']['level']

// The level of a Preparation stage's last record (D2), as the Configuration
// page's notices are drawn (configLevelStyle): done is plain with a check,
// completed with warnings is a caution with the triangle and failed a
// caution with the octagon (green and red are reserved); skipped and
// cancelled are plain, told apart by their icon. A stage never run is plain
// with the dashed circle. A warnings record is never drawn as done: another
// tone, another icon and the label the API sends (status_label).
const PREP_NOTICE_LEVELS: Partial<Record<PrepLevel, string>> = {
  done: 'success',
  warnings: 'warning',
  failed: 'danger',
}

const PREP_PLAIN: Partial<Record<PrepLevel, Icon>> = {
  skipped: IconCircleMinus,
  cancelled: IconBan,
}

export function prepLevelStyle(level: PrepLevel | null): Styled<Plain> {
  if (level === null) return styled('neutral', IconCircleDashed)
  const notice = PREP_NOTICE_LEVELS[level]
  if (notice !== undefined) return configLevelStyle(notice)
  return styled('neutral', PREP_PLAIN[level] ?? IconCircleDashed)
}

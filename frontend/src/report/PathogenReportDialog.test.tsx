import { MantineProvider } from '@mantine/core'
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { AlertCard } from '../dashboard/AlertCard'
import { OrganismCard } from '../organisms/OrganismCard'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithData, type Answers } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import reportCss from './report.css?raw'
import { theme } from '../theme/theme'
import { PathogenReportDialog } from './PathogenReportDialog'
import { ReportHost } from './ReportHost'
import { WORDS } from './words'

const base: Answers = {
  '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
}

/** Answers that record each path asked for, in order. */
function recording(bodies: Record<string, unknown>, calls: string[]): Answers {
  const out: Answers = { ...base }
  for (const [path, body] of Object.entries(bodies)) {
    out[path] = () => {
      calls.push(path)
      return Response.json(body)
    }
  }
  return out
}

const orgs = fixture('organisms', 'watched_detected_and_not').view
// The grafted B. anthracis card: NCBI taxid 1392, report taxid 4005020, which is what it opens by.
const alertCard = { ...fixture('alerts', 'one_critical').panel.cards[0], taxid: 1392, attribution_taxid: 4005020, report_key: 4005020, name: 'Bacillus anthracis' }
const watchedCard = { ...orgs.watched[1], entry_key: 1392 }
const unwatchedRow = { ...orgs.rows[0], taxid: 1234567 }

function cards() {
  return (
    <ReportHost>
      <ul data-testid="alert"><AlertCard card={alertCard} /></ul>
      <ul data-testid="watched"><OrganismCard row={watchedCard} view={orgs} /></ul>
      <ul data-testid="row"><OrganismCard row={unwatchedRow} view={orgs} /></ul>
    </ReportHost>
  )
}

async function loadedDialog(word: string): Promise<HTMLElement> {
  const dialog = await screen.findByRole('dialog')
  await within(dialog).findByText(word)
  return dialog
}

describe('PathogenReportDialog', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => {
    uninstallStreamFakes()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('opens from an alert card and from an organism card with the same report', async () => {
    const calls: string[] = []
    await renderWithData(cards(), {
      answers: recording({
        '/alerts/4005020/report': fixture('pathogen_report', 'grafted_from_alert'),
        '/watched/1392/report': fixture('pathogen_report', 'grafted_from_watched'),
        '/organisms/1234567/report': fixture('pathogen_report', 'not_watched'),
      }, calls),
    })
    const user = userEvent.setup()

    await user.click(within(screen.getByTestId('alert')).getByRole('button', { name: 'View Report' }))
    const fromAlert = (await loadedDialog('HIGH RISK THREAT LEVEL')).textContent
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    await user.click(within(screen.getByTestId('watched')).getByRole('button', { name: 'Details' }))
    const fromWatched = (await loadedDialog('HIGH RISK THREAT LEVEL')).textContent
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    // The alert card and the watched card of one entry show one report.
    expect(fromWatched).toBe(fromAlert)
    expect(fromAlert).toContain('Bacillus anthracis')

    // An unwatched row opens its own report, by its own taxid.
    await user.click(within(screen.getByTestId('row')).getByRole('button', { name: 'Details' }))
    const fromRow = await loadedDialog('Not on watchlist')
    expect(within(fromRow).getByText('1234567')).toBeInTheDocument()

    expect(calls).toEqual(['/alerts/4005020/report', '/watched/1392/report', '/organisms/1234567/report'])
  })

  it('opens each E. coli fork from its alert card and its watched card with the same report', async () => {
    // The three forks share the NCBI taxid 562; each alert card is told apart by its report taxid.
    const forks = [
      { name: 'Escherichia coli', node: 4000549, key: 562, alert: 'fork_e_coli_from_alert', watched: 'fork_e_coli' },
      { name: 'Escherichia coli_F', node: 4000553, key: 4000553, alert: 'fork_e_coli_f_from_alert', watched: 'fork_e_coli_f' },
    ] as const
    const calls: string[] = []
    const bodies: Record<string, unknown> = {}
    for (const f of forks) {
      bodies[`/alerts/${f.node}/report`] = fixture('pathogen_report', f.alert)
      bodies[`/watched/${f.key}/report`] = fixture('pathogen_report', f.watched)
    }
    await renderWithData(
      <ReportHost>
        {forks.map((f) => (
          <div key={f.name}>
            <ul data-testid={`alert-${f.key}`}>
              <AlertCard card={{ ...alertCard, name: f.name, taxid: 562, attribution_taxid: f.node, report_key: f.node }} />
            </ul>
            <ul data-testid={`watched-${f.key}`}>
              <OrganismCard row={{ ...watchedCard, name: f.name, entry_key: f.key }} view={orgs} />
            </ul>
          </div>
        ))}
      </ReportHost>, { answers: recording(bodies, calls) })
    const user = userEvent.setup()
    for (const f of forks) {
      const texts: (string | null)[] = []
      for (const id of [`alert-${f.key}`, `watched-${f.key}`]) {
        await user.click(within(screen.getByTestId(id)).getByRole('button'))
        texts.push((await loadedDialog('HIGH RISK THREAT LEVEL')).textContent)
        await user.keyboard('{Escape}')
        await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      }
      expect(texts[0], f.name).toContain(f.name)
      expect(texts[1], f.name).toBe(texts[0])
    }
    expect(calls).toEqual(['/alerts/4000549/report', '/watched/562/report', '/alerts/4000553/report', '/watched/4000553/report'])
  })

  it("words each card's report control as the current interface does, and shows none without a number to open", async () => {
    const mixed = fixture('alerts', 'mixed_tiers').panel.cards
    const byTier = (tier: string) => ({ ...(mixed.find((c) => c.tier === tier) as typeof alertCard), taxid: 1, attribution_taxid: null, report_key: 1 })
    await renderWithData(
      <ReportHost>
        <ul data-testid="critical"><AlertCard card={byTier('critical')} /></ul>
        <ul data-testid="high"><AlertCard card={byTier('high')} /></ul>
        <ul data-testid="watched"><AlertCard card={byTier('watched')} /></ul>
        <ul data-testid="no-taxid"><AlertCard card={{ ...alertCard, taxid: null, attribution_taxid: null, report_key: null }} /></ul>
        <ul data-testid="no-key"><OrganismCard row={{ ...watchedCard, entry_key: null }} view={orgs} /></ul>
      </ReportHost>, { answers: base })
    const control = (id: string) => within(screen.getByTestId(id)).queryAllByRole('button').map((b) => b.textContent)
    expect(control('critical')).toEqual(['View Report'])
    expect(control('high')).toEqual(['Report'])
    expect(control('watched')).toEqual(['Details'])
    expect(control('no-taxid')).toEqual([])
    expect(control('no-key')).toEqual([])
  })

  it('shows every field the API sends, verbatim', async () => {
    const body = fixture('pathogen_report', 'alert_with_negative_control')
    const r = body.report
    await renderWithData(<ReportHost />, {
      url: '/?report=alert:263',
      answers: { ...base, '/alerts/263/report': () => Response.json(body) },
    })
    const dialog = await loadedDialog(r.threat_label)
    const shown = (text: string) => expect(within(dialog).getAllByText(text, { exact: true }).length, text).toBeGreaterThan(0)
    for (const text of [
      r.threat_label, r.threat_meaning, r.name, r.common_name, r.annotation, r.category, r.bsl,
      '966', r.abundance_text, r.read_support_label, '263', r.action as string, ...r.notes,
      r.generated_at_text, r.taxid_validation_label as string, r.detected_in_text as string,
      r.across_samples_text as string, r.lineage_text as string,
      ...r.validation.flatMap((v) => [v.label, v.detail]), ...r.references.map((l) => l.label),
    ]) shown(text)
    // The sample the reads are of, and the negative control named with its mark.
    shown('Sample: All Samples')
    const control = within(dialog).getByText('barcode04 (6 reads)')
    expect(within(control.parentElement as HTMLElement).getByText('negative control')).toBeInTheDocument()
    expect(within(dialog).queryByText('barcode01 (900 reads)', { exact: true })).toBeNull()
    // The explanations are titles, as in the current interface.
    expect(within(dialog).getByText('Read support')).toHaveAttribute('title', r.read_support_tooltip)
    expect(within(dialog).getByText(r.bsl)).toHaveAttribute('title',
      'Biosafety containment level required for handling this organism (BSL-1 = low risk, BSL-4 = highest risk)')
    expect(within(dialog).getByText(r.threat_label)).toHaveAttribute('title', r.threat_meaning)
  })

  it('states N/A where the report has no reads or no taxid, and a GTDB lineage when that is what is sent', async () => {
    const gone = fixture('pathogen_report', 'error_from_watched')
    const notDetected = fixture('pathogen_report', 'watched_not_detected')
    const gtdb = { ...notDetected, report: { ...notDetected.report, lineage_text: null, gtdb_lineage_text: 'd__Bacteria;p__Pseudomonadota' } }
    const view = await renderWithData(<ReportHost />, {
      url: '/?report=watched:7',
      answers: { ...base, '/watched/7/report': () => Response.json(gone), '/watched/8/report': () => Response.json(gtdb) },
    })
    let dialog = await loadedDialog('Report unavailable')
    expect(within(dialog).getAllByText('N/A').length).toBe(3)  // reads, abundance text as sent, taxid
    expect(within(dialog).getByText(gone.report.notes[0])).toBeInTheDocument()
    await act(async () => { await view.router.navigate({ to: '/', search: { report: 'watched:8' } }) })
    dialog = await loadedDialog('CRITICAL THREAT LEVEL')
    expect(within(dialog).getByText('GTDB lineage')).toBeInTheDocument()
    expect(within(dialog).getByText('d__Bacteria;p__Pseudomonadota')).toBeInTheDocument()
    expect(within(dialog).queryByText('Lineage')).toBeNull()
  })

  it('is red only for the alarm tone the API sends, never for a threat level alone', async () => {
    const cases = [
      ['alert_one_sample', 'danger'],          // alarm: critical, at its threshold
      ['below_threshold_watched', 'caution'],  // warning: detected below it
      ['watched_not_detected', 'neutral'],     // neutral: critical, no reads
      ['not_watched', 'neutral'],
      ['error', 'neutral'],
    ] as const
    const answers: Answers = { ...base }
    cases.forEach(([name], i) => { answers[`/organisms/${i + 1}/report`] = () => Response.json(fixture('pathogen_report', name)) })
    const view = await renderWithData(<ReportHost />, { url: '/?report=organism:1', answers })
    for (const [i, [name, tone]] of cases.entries()) {
      await act(async () => { await view.router.navigate({ to: '/', search: { report: `organism:${i + 1}` } }) })
      const r = fixture('pathogen_report', name).report
      const dialog = await loadedDialog(r.threat_label)
      const toned = [...dialog.querySelectorAll('[data-tone]')].filter((el) =>
        el.classList.contains('nm-report-threat') || el.classList.contains('nm-report-action'))
      expect(toned.length, name).toBeGreaterThan(0)
      for (const el of toned) expect(el.getAttribute('data-tone'), name).toBe(tone)
      // The threat level stays in words.
      expect(within(dialog).getByText(r.threat_label)).toBeInTheDocument()
    }
  })

  it("a 404 for a taxid shows the server's sentence", async () => {
    const sentence = 'No alert card or watched entry for taxid 999.'
    let asked = 0
    const view = await renderWithData(<ReportHost><p>The page</p></ReportHost>, {
      url: '/?sample=barcode01&report=alert:999',
      answers: {
        ...base,
        '/alerts/999/report?sample=barcode01': () => {
          asked += 1
          return Response.json({ detail: sentence }, { status: 404 })
        },
      },
    })
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText(sentence)).toBeInTheDocument()
    expect(asked).toBe(1)  // a 404 is not asked again
    await userEvent.setup().click(within(dialog).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(view.router.state.location.search).toEqual({ sample: 'barcode01' })
    expect(screen.getByText('The page')).toBeInTheDocument()
  })

  it('a failed request says so and offers Retry', async () => {
    await renderWithData(<ReportHost />, {
      url: '/?report=organism:5',
      answers: { ...base, '/organisms/5/report': () => new Response('no', { status: 500 }) },
    })
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText('The pathogen report could not be loaded', {}, { timeout: 5000 })).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  }, 12000)

  it('keeps the report on screen marked not current when a refetch fails', async () => {
    let healthy = true
    const body = fixture('pathogen_report', 'alert_one_sample')
    const view = await renderWithData(<ReportHost />, {
      url: '/?report=alert:263',
      answers: { ...base, '/alerts/263/report': () => (healthy ? Response.json(body) : new Response('no', { status: 500 })) },
    })
    const dialog = await loadedDialog('CRITICAL THREAT LEVEL')
    expect(within(dialog).queryByText(/Not current/)).toBeNull()
    healthy = false
    await act(async () => { await view.client.invalidateQueries({ queryKey: ['report'] }) })
    expect(await within(dialog).findByText(/Not current/, {}, { timeout: 8000 })).toBeInTheDocument()
    expect(within(dialog).getByText('CRITICAL THREAT LEVEL')).toBeInTheDocument()
  }, 12000)

  it('a malformed report parameter opens nothing and makes no request', async () => {
    const fetchSpy = vi.fn()
    const view = await renderWithData(<ReportHost><p>The page</p></ReportHost>, {
      url: '/?report=alert:abc',
      answers: new Proxy(base, {
        get: (target, path: string) => target[path] ?? (() => { fetchSpy(path); return new Response('no', { status: 500 }) }),
      }),
    })
    await act(async () => { await new Promise((r) => setTimeout(r, 20)) })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(screen.getByText('The page')).toBeInTheDocument()
    // The router keeps the text as it is; it names no opening.
    expect(view.router.state.location.search).toEqual({ report: 'alert:abc' })
  })

  it('a reload keeps the dialog open, for the sample in the URL', async () => {
    const calls: string[] = []
    const view = await renderWithData(<ReportHost />, {
      url: '/?sample=barcode01&report=watched:1392',
      answers: recording({ '/watched/1392/report?sample=barcode01': fixture('pathogen_report', 'grafted_from_watched') }, calls),
    })
    await loadedDialog('HIGH RISK THREAT LEVEL')
    expect(calls).toEqual(['/watched/1392/report?sample=barcode01'])
    await userEvent.setup().click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(view.router.state.location.search).toEqual({ sample: 'barcode01' })
  })

  it('traps focus, closes on Escape and returns focus to the control that opened it', async () => {
    const view = await renderWithData(cards(), {
      answers: { ...base, '/alerts/4005020/report': () => Response.json(fixture('pathogen_report', 'grafted_from_alert')) },
    })
    const user = userEvent.setup()
    const opener = within(screen.getByTestId('alert')).getByRole('button', { name: 'View Report' })
    await user.click(opener)
    const dialog = await loadedDialog('HIGH RISK THREAT LEVEL')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog).toHaveAccessibleName('Pathogen Report')
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true))
    for (let i = 0; i < 12; i += 1) {
      await user.tab()
      expect(dialog.contains(document.activeElement), `tab ${i}`).toBe(true)
    }
    expect(await axeViolations(dialog)).toEqual([])
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(view.router.state.location.search).toEqual({})
    await waitFor(() => expect(document.activeElement).toBe(opener))
  })

  it('the print rules apply only while a report is open, so the catalogue prints its example-data notice', () => {
    const block = /@media print\s*{([\s\S]*)}\s*$/.exec(reportCss.replace(/\/\*[\s\S]*?\*\//g, '').trim())?.[1] ?? ''
    const rules = [...block.matchAll(/([^{}]+){([^{}]*)}/g)]
    const selectors = (pattern: RegExp) => rules.filter((m) => pattern.test(m[2]))
      .flatMap((m) => m[1].split(',').map((sel) => sel.trim()))
    const none = selectors(/display:\s*none/)
    const invisible = selectors(/visibility:\s*hidden/)
    const visible = selectors(/visibility:\s*visible/)
    expect(none.length * invisible.length * visible.length).toBeGreaterThan(0)
    // Left out by display:none on the element or an ancestor; else hidden by
    // a visibility:hidden rule that no visibility:visible rule overrides
    // (the specificity of the two is pinned in "Print prints the dialog only").
    const hidden = (el: Element) => {
      for (let node: Element | null = el; node !== null; node = node.parentElement) {
        const n = node
        if (none.some((sel) => n.matches(sel))) return true
      }
      return invisible.some((sel) => el.matches(sel)) && !visible.some((sel) => el.matches(sel))
    }
    // The catalogue, printed with no report open: its notice stays.
    document.body.innerHTML = '<div id="root"><div class="nm-shell"><main class="nm-main"><div class="nm-catalogue">'
      + '<div class="nm-cat-notice-print" data-catalogue-notice="print">Examples only.</div></div></main></div></div>'
    const notice = document.querySelector('[data-catalogue-notice="print"]') as Element
    expect(hidden(notice)).toBe(false)
    // With a report open, the page is left out and the dialog's content printed.
    document.body.insertAdjacentHTML('beforeend',
      '<div data-portal="true"><div class="nm-report-root"><div class="nm-report-print"><p id="content">Report</p>'
      + '<div class="nm-report-actions"><button>Print Report</button></div></div></div></div>')
    expect(hidden(notice)).toBe(true)
    expect(hidden(document.getElementById('content') as Element)).toBe(false)
    expect(hidden(document.querySelector('.nm-report-actions button') as Element)).toBe(true)
    document.body.innerHTML = ''
  })

  it('keeps the report on screen while the dialog closes, and drops it after', async () => {
    // Transitions on (no test environment), so the close animation runs.
    function Closable() {
      const [opening, setOpening] = useState<{ kind: 'alert'; key: number } | null>({ kind: 'alert', key: 263 })
      return (
        <MantineProvider theme={theme}>
          <PathogenReportDialog opening={opening} sample={undefined} onClose={() => setOpening(null)} />
        </MantineProvider>
      )
    }
    const view = await renderWithData(<Closable />, {
      answers: recording({ '/alerts/263/report': fixture('pathogen_report', 'alert_one_sample') }, []),
    })
    fireEvent.click(within(await loadedDialog('CRITICAL THREAT LEVEL')).getByRole('button', { name: WORDS.close }))
    expect(screen.getByText('CRITICAL THREAT LEVEL')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('CRITICAL THREAT LEVEL')).toBeNull(), { timeout: 2000 })
    view.unmount()
  })

  it('Go to Validation keeps the sample and closes the dialog', async () => {
    const report = fixture('pathogen_report', 'alert_one_sample')
    const route = '/organisms/100001/report'
    const show = async (result: typeof report.report.result, query: string) => {
      const { router, unmount } = await renderWithData(<ReportHost />, {
        url: `/organisms${query}report=organism:100001`,
        answers: recording({
          [route]: { ...report, report: { ...report.report, result } },
          [`${route}?sample=barcode02`]: { ...report, report: { ...report.report, result } },
        }, []),
      })
      const dialog = await loadedDialog(report.report.threat_label)
      await userEvent.click(within(dialog).getByRole('link', { name: WORDS.goToValidation }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      const { pathname, search, state } = router.state.location
      unmount()
      return { pathname, search, landed: (state as { result?: string }).result }
    }
    // The organism's result in the sample in view is the one selected there.
    expect(await show({ sample: 'barcode02', method: 'blast', result_key: 'barcode02|263|blast' }, '?sample=barcode02&')).toEqual({
      pathname: '/validation', search: { sample: 'barcode02', read: 'barcode02|263|blast' }, landed: 'barcode02|263|blast',
    })
    expect(await show({ sample: 'barcode02', method: 'minimap2', result_key: 'barcode02|263|minimap2' }, '?')).toEqual({
      pathname: '/validation', search: { tab: 'coverage', coverage: 'barcode02|263|minimap2' }, landed: 'barcode02|263|minimap2',
    })
    // Without a result, the page for the sample.
    expect(await show(null, '?sample=barcode02&')).toEqual({
      pathname: '/validation', search: { sample: 'barcode02' }, landed: undefined,
    })
  })

  it('Print prints the dialog only', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    await renderWithData(<ReportHost />, {
      url: '/?report=alert:263',
      answers: { ...base, '/alerts/263/report': () => Response.json(fixture('pathogen_report', 'alert_one_sample')) },
    })
    const dialog = await loadedDialog('CRITICAL THREAT LEVEL')
    await userEvent.setup().click(within(dialog).getByRole('button', { name: 'Print Report' }))
    expect(print).toHaveBeenCalledTimes(1)
    // The print stylesheet leaves out everything but the dialog's content and
    // its controls, and lets the content run over pages.
    expect(dialog).toHaveClass('nm-report-print')
    const css = reportCss.replace(/\/\*[\s\S]*?\*\//g, '')
    const block = /@media print\s*{([\s\S]*)}\s*$/.exec(css.trim())?.[1] ?? ''
    // Each rule that leaves the page out applies only while the dialog is in
    // the document; the guard sits in :where() so that the hiding rule keeps
    // body *'s specificity and .nm-report-print * still outranks it.
    expect(block).toMatch(/body:where\(:has\(\.nm-report-print\)\)\s*>\s*\*:not\(:has\(\.nm-report-print\)\)\s*{\s*display:\s*none\s*!important;?\s*}/)
    expect(block).toMatch(/body:where\(:has\(\.nm-report-print\)\)\s+\*\s*{\s*visibility:\s*hidden;?\s*}/)
    expect(block).toMatch(/\.nm-report-print,\s*\.nm-report-print\s+\*\s*{\s*visibility:\s*visible;?\s*}/)
    expect(block).toMatch(/\.nm-report-actions\s*{\s*display:\s*none\s*!important;?\s*}/)
    expect(within(dialog).getByRole('button', { name: 'Print Report' }).closest('.nm-report-actions')).not.toBeNull()
  })
})

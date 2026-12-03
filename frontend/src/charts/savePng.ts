// A drawn chart saved as a PNG file, made in the browser (plan 4c, D7): the
// chart's SVG is copied, its styles are written onto the copy as the light
// scheme resolves them (whatever scheme the page is in, so a file from a dark
// page is legible on white), the copy is drawn on a canvas at a given pixel
// density, and the canvas is saved. Nothing is written on the server.

import { schemeVariables } from '../theme/theme'
import { tokens } from '../theme/tokens'

const SVG_NS = 'http://www.w3.org/2000/svg'

// The browser's own failures. Dash wrote its images on the server with
// kaleido and has no such step.
/** No 2D canvas: the browser cannot draw the image. */
export const NO_CANVAS = 'The image could not be made: the browser provided no canvas to draw on.'
/** The serialised chart could not be read back as an image. */
export const NO_IMAGE = 'The image could not be made: the browser could not read the chart.'
/** The canvas gave no PNG data. */
export const NO_PNG = 'The image could not be made: the browser returned no PNG data.'

/** The properties that decide how a shape is painted. */
const PAINT = [
  'fill', 'fill-opacity', 'stroke', 'stroke-width', 'stroke-opacity', 'stroke-dasharray',
  'stroke-linecap', 'stroke-linejoin', 'opacity', 'vector-effect',
] as const
/** And, for text, how it is set. */
const FONT = ['font-family', 'font-size', 'font-weight', 'font-style', 'text-anchor'] as const

/**
 * A value with every `var(--name, fallback)` replaced by the variable's value
 * on the element. A browser resolves variables in computed values already; a
 * test DOM (jsdom) does not, and the copy must hold no variable the image
 * cannot resolve.
 */
function resolveVars(value: string, cs: CSSStyleDeclaration): string {
  let out = value
  for (let i = 0; i < 5 && out.includes('var('); i++) {
    out = out.replace(/var\(\s*(--[A-Za-z0-9_-]+)\s*(?:,\s*([^()]*))?\)/g, (_m, name: string, fallback?: string) =>
      cs.getPropertyValue(name).trim() || (fallback ?? '').trim())
  }
  return out.includes('var(') ? '' : out.trim()
}

/** Write the element's computed paint (and, for text, font) onto its own style. */
function inlineStyle(el: Element): void {
  if (!(el instanceof SVGElement)) return
  const cs = getComputedStyle(el)
  const tag = el.tagName.toLowerCase()
  const props: readonly string[] = tag === 'text' || tag === 'tspan' ? [...PAINT, ...FONT] : PAINT
  for (const p of props) {
    const v = resolveVars(cs.getPropertyValue(p), cs)
    if (v) el.style.setProperty(p, v)
  }
}

/** The SVG's coordinate box: its viewBox, else its width and height attributes. */
function boxOf(svg: SVGSVGElement): [number, number, number, number] {
  const vb = (svg.getAttribute('viewBox') ?? '').trim().split(/[\s,]+/).map(Number)
  if (vb.length === 4 && vb.every(Number.isFinite) && vb[2] > 0 && vb[3] > 0) return [vb[0], vb[1], vb[2], vb[3]]
  const w = Number(svg.getAttribute('width'))
  const h = Number(svg.getAttribute('height'))
  return [0, 0, Number.isFinite(w) && w > 0 ? w : 600, Number.isFinite(h) && h > 0 ? h : 180]
}

/**
 * A copy of `svg` ready to be drawn outside the page: tooltips removed, every
 * shape's paint written inline as the light scheme resolves it, a size in
 * user units, and a rectangle of `background` under everything. The copy is
 * styled inside a detached-from-view holder that carries the light scheme's
 * variables, so the page's own scheme does not reach it; the holder is
 * removed before this returns, and `svg` is not changed.
 */
export function prepareSvgForExport(svg: SVGSVGElement, background = '#FFFFFF'): SVGSVGElement {
  const copy = svg.cloneNode(true) as SVGSVGElement
  for (const t of [...copy.querySelectorAll('title')]) t.remove()
  const holder = document.createElement('div')
  holder.setAttribute('data-export-light', '')
  holder.setAttribute('data-mantine-color-scheme', 'light')
  holder.setAttribute('aria-hidden', 'true')
  holder.style.cssText = 'position: fixed; left: -100000px; top: 0; pointer-events: none; color-scheme: light'
  for (const [name, value] of Object.entries(schemeVariables('light'))) holder.style.setProperty(name, value)
  holder.appendChild(copy)
  document.body.appendChild(holder)
  try {
    for (const el of [copy, ...copy.querySelectorAll('*')]) inlineStyle(el)
  } finally {
    holder.remove()
  }
  const [x, y, w, h] = boxOf(copy)
  copy.setAttribute('width', String(w))
  copy.setAttribute('height', String(h))
  const bg = document.createElementNS(SVG_NS, 'rect')
  bg.setAttribute('data-export-background', '')
  bg.setAttribute('x', String(x))
  bg.setAttribute('y', String(y))
  bg.setAttribute('width', String(w))
  bg.setAttribute('height', String(h))
  bg.style.setProperty('fill', background)
  copy.insertBefore(bg, copy.firstChild)
  return copy
}

/**
 * The chart as a PNG: the prepared copy (prepareSvgForExport) drawn on a
 * canvas of `scale` pixels per user unit over `background`. Rejects with a
 * stated error when the browser cannot draw it.
 */
export async function svgToPng(svg: SVGSVGElement, { scale, background }: { scale: number; background: string }): Promise<Blob> {
  const prepared = prepareSvgForExport(svg, background)
  const width = Number(prepared.getAttribute('width'))
  const height = Number(prepared.getAttribute('height'))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(width * scale))
  canvas.height = Math.max(1, Math.round(height * scale))
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error(NO_CANVAS)
  const image = new Image()
  // A data URL: the page's content security policy allows images from data:.
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(prepared))}`
  try {
    await image.decode()
  } catch {
    throw new Error(NO_IMAGE)
  }
  ctx.fillStyle = background
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error(NO_PNG))), 'image/png')
  })
}

/** Hand `blob` to the browser as a download named `name`. */
export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.style.display = 'none'
  document.body.appendChild(a)
  a.click()
  a.remove()
  // Revoked later: the download reads the object after the click returns.
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

// ------------------------------------------------------------------------
// A figure as one SVG: the chart's title and text around its plot
// ------------------------------------------------------------------------

// The file's layout, in user units (pixels at a scale of 1).
const WIDTH = 700
const MARGIN = 16
const CONTENT = WIDTH - 2 * MARGIN
const PLOT_HEIGHT = 320
// An estimate of a character's advance at each size, for wrapping and for
// deciding whether axis labels must be turned.
const CHAR = { title: 9, note: 7, label: 6.5, tick: 6.2 }

const FONT_FAMILY = tokens.fontFamily
const STYLE = {
  title: `fill: var(--nm-text); font-family: ${FONT_FAMILY}; font-size: 16px; font-weight: 600`,
  note: `fill: var(--nm-text); font-family: ${FONT_FAMILY}; font-size: 13px`,
  label: `fill: var(--nm-text-muted); font-family: ${FONT_FAMILY}; font-size: 12px`,
  tick: `fill: var(--nm-text-muted); font-family: ${FONT_FAMILY}; font-size: 11px`,
}

/** The text split into lines of at most `max` characters, at spaces where it can be. */
function wrap(text: string, max: number): string[] {
  const lines: string[] = []
  let line = ''
  for (const word of text.split(/\s+/).filter(Boolean)) {
    if (line && line.length + 1 + word.length > max) {
      lines.push(line)
      line = word
    } else line = line ? `${line} ${word}` : word
  }
  if (line) lines.push(line)
  return lines
}

function textEl(text: string, x: number, y: number, style: string, anchor: 'start' | 'middle' | 'end' = 'start'): SVGTextElement {
  const t = document.createElementNS(SVG_NS, 'text')
  t.setAttribute('x', String(Math.round(x * 10) / 10))
  t.setAttribute('y', String(Math.round(y * 10) / 10))
  t.setAttribute('style', `${style}; text-anchor: ${anchor}`)
  t.textContent = text
  return t
}

/** The bar chart's axis labels: each one's text and its column span of the grid. */
function axisLabels(figure: HTMLElement): { text: string; centre: number; slot: number }[] {
  const grid = figure.querySelector('.nm-chart-axis-labels')
  if (!grid) return []
  const columns = Number(/repeat\(\s*(\d+)/.exec(grid.getAttribute('style') ?? '')?.[1] ?? 0)
  if (!(columns > 0)) return []
  return [...grid.querySelectorAll('[data-axis-label]')].flatMap((span) => {
    const m = /grid-column:\s*(\d+)\s*\/\s*span\s*(\d+)/.exec(span.getAttribute('style') ?? '')
    const text = span.textContent ?? ''
    if (!m || !text) return []
    const start = Number(m[1]) - 1
    const width = Number(m[2])
    return [{ text, centre: MARGIN + (CONTENT * (start + width / 2)) / columns, slot: (CONTENT * width) / columns }]
  })
}

/**
 * One SVG of a chart as the page draws it, to be saved as a file: the title,
 * the chart's caption, the y-axis label, the plot, the time or value ticks
 * under it and the bar labels, and `caption` (what the charts measure) at the
 * foot. `figure` is the chart's `figure.nm-chart` element (LineChart,
 * BarChart). A chart that was not drawn (`figure` null) is the title and
 * `note`, the sentence the page shows in its place, so the file states what
 * the page states.
 */
export function figureForExport({ title, figure, note, caption }: {
  title: string
  figure: HTMLElement | null
  note?: string
  caption?: string
}): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg')
  let y = MARGIN
  svg.appendChild(textEl(title, MARGIN, y + 16, STYLE.title))
  y += 28
  const plot = figure?.querySelector('svg.nm-chart-svg') as SVGSVGElement | null | undefined
  if (!figure || !plot) {
    for (const line of wrap(note ?? '', Math.floor(CONTENT / CHAR.note))) {
      svg.appendChild(textEl(line, MARGIN, y + 13, STYLE.note))
      y += 18
    }
  } else {
    const own = figure.querySelector('figcaption')?.textContent ?? ''
    for (const line of wrap(own, Math.floor(CONTENT / CHAR.label))) {
      svg.appendChild(textEl(line, MARGIN, y + 12, STYLE.label))
      y += 16
    }
    const yLabel = figure.querySelector('.nm-chart-ylabel')?.textContent ?? ''
    if (yLabel) {
      svg.appendChild(textEl(yLabel, MARGIN, y + 12, STYLE.label))
      y += 18
    }
    const copy = plot.cloneNode(true) as SVGSVGElement
    copy.setAttribute('x', String(MARGIN))
    copy.setAttribute('y', String(y))
    copy.setAttribute('width', String(CONTENT))
    copy.setAttribute('height', String(PLOT_HEIGHT))
    svg.appendChild(copy)
    y += PLOT_HEIGHT + 4
    const ticks = [...figure.querySelectorAll('.nm-chart-ticks > span')].map((s) => s.textContent ?? '')
    if (ticks.some(Boolean)) {
      ticks.forEach((text, i) => {
        if (!text) return
        const last = ticks.length - 1
        const at = last === 0 ? MARGIN : MARGIN + (CONTENT * i) / last
        const anchor = i === 0 ? 'start' : i === last ? 'end' : 'middle'
        svg.appendChild(textEl(text, at, y + 11, STYLE.tick, anchor))
      })
      y += 16
    }
    const labels = axisLabels(figure)
    if (labels.length) {
      const turned = labels.some((l) => l.text.length * CHAR.tick > l.slot)
      if (turned) {
        const longest = Math.max(...labels.map((l) => l.text.length * CHAR.tick))
        for (const l of labels) {
          const t = textEl(l.text, l.centre, y + 10, STYLE.tick, 'end')
          t.setAttribute('transform', `rotate(-45 ${Math.round(l.centre * 10) / 10} ${y + 10})`)
          svg.appendChild(t)
        }
        y += Math.ceil(longest * 0.71) + 14
      } else {
        for (const l of labels) svg.appendChild(textEl(l.text, l.centre, y + 11, STYLE.tick, 'middle'))
        y += 16
      }
    }
  }
  if (caption) {
    y += 8
    for (const line of wrap(caption, Math.floor(CONTENT / CHAR.label))) {
      svg.appendChild(textEl(line, MARGIN, y + 12, STYLE.label))
      y += 16
    }
  }
  const height = Math.ceil(y + MARGIN)
  svg.setAttribute('viewBox', `0 0 ${WIDTH} ${height}`)
  svg.setAttribute('width', String(WIDTH))
  svg.setAttribute('height', String(height))
  return svg
}

import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { keepFocus } from './keepFocus'

// jsdom leaves the focus on a control that is disabled, where a browser takes
// it; `disable` does both. The browser itself is tested in tests/e2e
// (test_the_keyboard_focus_stays_on_the_run_control and
// test_a_switch_keeps_the_keyboard_focus).
const button = (id: string) => document.getElementById(id) as HTMLButtonElement
const settle = () => new Promise((done) => setTimeout(done, 0))
async function disable(id: string) {
  button(id).blur()
  button(id).disabled = true
  await settle()
}
async function enable(id: string) {
  button(id).disabled = false
  await settle()
}

describe('keepFocus', () => {
  let stop: () => void
  beforeEach(() => {
    document.body.innerHTML = '<button id="a">a</button><button id="b">b</button><div id="dialog"><button id="c">c</button></div>'
    stop = keepFocus(document)
  })
  afterEach(() => {
    stop()
    document.body.innerHTML = ''
  })

  it('gives the focus back to a control that was disabled and is enabled again', async () => {
    button('a').focus()
    await disable('a')
    expect(document.activeElement).toBe(document.body)
    await enable('a')
    expect(document.activeElement).toBe(button('a'))
  })

  it('leaves a user who has moved on where they are', async () => {
    button('a').focus()
    await disable('a')
    button('b').focus()
    await enable('a')
    expect(document.activeElement).toBe(button('b'))
  })

  it('does nothing after a press elsewhere on the page', async () => {
    button('a').focus()
    await disable('a')
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }))
    await enable('a')
    expect(document.activeElement).toBe(document.body)
  })

  it("goes to a dialog's opener when the dialog is gone", async () => {
    button('a').focus()
    button('c').focus()
    button('c').blur()
    document.getElementById('dialog')?.remove()
    await settle()
    expect(document.activeElement).toBe(button('a'))
  })

  it('waits while the control that lost the focus is still disabled', async () => {
    button('a').focus()
    await disable('a')
    expect(document.activeElement).toBe(document.body)
    await enable('a')
    expect(document.activeElement).toBe(button('a'))
  })

  it("goes to the opener when the dialog's own button was the one waiting", async () => {
    // A dialog waits for its request with its buttons disabled, and goes when
    // the answer comes: what is left to take the focus is its opener.
    button('a').focus()
    button('c').focus()
    await disable('c')
    button('a').disabled = true
    await settle()
    button('c').disabled = false
    document.getElementById('dialog')?.remove()
    await enable('a')
    expect(document.activeElement).toBe(button('a'))
  })

  it('leaves the focus where the operator put it when they left a control themselves', async () => {
    // Acknowledge: the operator pressed a button, moved to another control
    // and left that one too; the answer must not bring them back.
    button('a').focus()
    await disable('a')
    button('b').focus()
    button('b').blur()
    await settle()
    await enable('a')
    expect(document.activeElement).toBe(document.body)
  })

  it('takes no focus for a control that never had it', async () => {
    await disable('b')
    await enable('b')
    expect(document.activeElement).toBe(document.body)
  })
})

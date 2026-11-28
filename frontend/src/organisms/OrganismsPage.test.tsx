import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    ...extra,
  }
}

describe('OrganismsPage frame', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('loads lazily at /organisms and shows the view of All Samples', async () => {
    const body = fixture('organisms', 'all_samples')
    await renderApp({ url: '/organisms', answers: answers({ '/organisms': () => Response.json(body) }) })
    const frame = await screen.findByTestId('organisms-frame')
    expect(frame).toHaveTextContent(`${body.view.sample} ${body.view.state}`)
  })

  it('asks for the sample named in the root search', async () => {
    const body = fixture('organisms', 'one_sample')
    await renderApp({
      url: '/organisms?sample=barcode02',
      answers: answers({ '/samples/barcode02/organisms': () => Response.json(body) }),
    })
    expect(await screen.findByTestId('organisms-frame')).toHaveTextContent(`${body.view.sample} ${body.view.state}`)
  })
})

// The Deployment page's test kit: the shell's routes and the page's, the
// fixtures by name, and the page's sections and notice regions. Shared by
// the tests of the verify and import sections.

import { act, screen, within } from '@testing-library/react'
import { vi } from 'vitest'

import type { ConfigFoldersResponse, DeploymentResponse, JobView } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { OWN_WORDS, WORDS } from '../deployment/words'
import { fixture } from './fixtures'
import { renderApp } from './render'
import { json, serve, type Routes } from './serve'
import { FakeEventSource } from './streamFakes'

export const view = (name: string): DeploymentResponse => structuredClone(fixture('deployment', name))
export const job = (name: string, id: string): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })
/** The 202 of a deployment write route for a job of `kind`, with `id`. */
export const started = (kind: 'bundle_export' | 'bundle_verify' | 'bundle_import', id: string) =>
  ({ job: { ...fixture('deployment_job_started', kind).job, id } })
export const detail = (name: string) => structuredClone(fixture('deployment_detail', name))
export const defaults = fixture('deployment_defaults', 'default')

/** A folder listing of the folder browser, in folder or bundle mode. */
export function folders(path: string, files: { name: string; path: string }[] = []): ConfigFoldersResponse {
  return {
    path, parent: '/data', more: null, error: null,
    folders: [{ name: 'old', path: `${path}/old`, link: false }],
    files: files.map((f) => ({ ...f, link: false })),
  }
}

/** The shell's routes and the page's, by "METHOD /path". */
export function shell(extra: Routes): Routes {
  return {
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    'GET /jobs': json({ jobs: [] }),
    'GET /deployment/defaults': json(defaults),
    'GET /deployment/estimate': json(fixture('deployment_estimate', 'default')),
    ...extra,
  }
}

export const main = () => screen.getByRole('main')
export const importSection = () => within(within(main()).getByRole('region', { name: WORDS.importTitle }))
export const importPolite = () => screen.getByRole('status', { name: OWN_WORDS.importNotices })
export const importAssertive = () => screen.getByRole('alert', { name: OWN_WORDS.importNotices })
export const verifyPolite = () => screen.getByRole('status', { name: OWN_WORDS.verifyNotices })
export const verifyAssertive = () => screen.getByRole('alert', { name: OWN_WORDS.verifyNotices })
export const bundleField = () => importSection().getByRole('textbox', { name: WORDS.bundlePath })
export const krakenField = () => importSection().getByRole('textbox', { name: WORDS.speciesDb })
export const importButton = () => importSection().getByRole('button', { name: WORDS.importTitle })
export const verifyButton = () => importSection().getByRole('button', { name: WORDS.verify })

/** Render the app at the Deployment page with `body` as its view; wait for the import section. */
export async function show(body: DeploymentResponse, extra: Routes = {}, url = '/deployment') {
  const fetch = serve(shell({ 'GET /deployment': json(body), ...extra }))
  const result = await renderApp({ url })
  await within(main()).findByRole('region', { name: WORDS.importTitle })
  return { ...result, fetch }
}

/** Emit a server event on the page's stream and let it be handled. */
export async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

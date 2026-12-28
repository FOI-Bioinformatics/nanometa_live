import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ConfigFoldersResponse } from '../api/client'
import { renderWithData } from '../test/render'
import { json, requests, serve } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { FolderDialog } from './FolderDialog'
import { OWN_WORDS, WORDS } from './folderWords'

const BUNDLES: ConfigFoldersResponse = {
  path: '/data', parent: '/', more: null, error: null,
  folders: [{ name: 'old', path: '/data/old', link: false }],
  files: [{ name: 'mobile_lab_bundle.tar.gz', path: '/data/mobile_lab_bundle.tar.gz', link: false }],
}

describe('FolderDialog in bundle mode', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => {
    uninstallStreamFakes()
    vi.restoreAllMocks()
  })

  it('asks for the bundles of the folder, lists them and selects the bundle chosen', async () => {
    const fetch = serve({ 'GET /config/folders': json(BUNDLES) })
    const onSelect = vi.fn()
    await renderWithData(<FolderDialog mode="bundle" start="/data" onSelect={onSelect} onClose={() => {}} />)
    const dialog = await screen.findByRole('dialog', { name: OWN_WORDS.bundleTitle })
    expect(within(dialog).getByText(OWN_WORDS.bundleHelp)).toBeInTheDocument()
    const bundles = within(await within(dialog).findByRole('list', { name: OWN_WORDS.bundleList }))
    expect(requests(fetch, 'GET /config/folders')[0].url.searchParams.get('mode')).toBe('bundle')
    // Select waits until a bundle is chosen.
    expect(within(dialog).getByRole('button', { name: WORDS.folderSelect })).toBeDisabled()
    fireEvent.click(bundles.getByText('mobile_lab_bundle.tar.gz'))
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.folderSelect }))
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith('/data/mobile_lab_bundle.tar.gz'))
  })
})

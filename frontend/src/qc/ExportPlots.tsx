import { Button, Group, Modal, TextInput } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { useState } from 'react'

import { WORDS } from './words'

/**
 * Export Plots: the button and the dialog of the current interface, which
 * asks for the base of the file names (Dash's "qc_plots" when left empty).
 * Dash's Export Directory is not asked for: the files are browser downloads
 * and land where the browser saves downloads. `onExport` is handed the base
 * as typed; the button is disabled while an export is made (`busy`).
 */
export function ExportPlots({ busy, onExport }: { busy: boolean; onExport: (base: string) => void }) {
  const [open, setOpen] = useState(false)
  const [base, setBase] = useState('')
  return (
    <>
      <Button
        variant="default"
        size="xs"
        leftSection={<IconDownload size={14} aria-hidden="true" />}
        disabled={busy}
        onClick={() => setOpen(true)}
      >
        {WORDS.exportPlots}
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={WORDS.exportPlotsTitle} centered withCloseButton={false}>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            setOpen(false)
            onExport(base)
          }}
        >
          <TextInput
            label={WORDS.baseFilename}
            placeholder={WORDS.baseFilenamePlaceholder}
            value={base}
            spellCheck={false}
            onChange={(e) => setBase(e.currentTarget.value)}
          />
          <Group justify="flex-end" mt="md">
            <Button type="submit">{WORDS.exportButton}</Button>
            <Button variant="default" onClick={() => setOpen(false)}>{WORDS.cancel}</Button>
          </Group>
        </form>
      </Modal>
    </>
  )
}

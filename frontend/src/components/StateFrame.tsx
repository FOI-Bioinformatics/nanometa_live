import { Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { toneStyle } from '../theme/tone'

// The wording of each non-ready state is the caller's: "no data yet" and
// "measured, nothing found" are different statements, and a failed request or
// stale data must always say so. The union makes each text required.
export type StateFrameProps =
  | { state: 'loading' | 'ready'; children: ReactNode }
  | { state: 'empty'; emptyText: string; children: ReactNode }
  | { state: 'error'; errorText: string; onRetry?: () => void; children: ReactNode }
  | { state: 'stale'; staleText: string; children: ReactNode }

export function StateFrame(props: StateFrameProps) {
  switch (props.state) {
    case 'loading':
      return (
        <Stack gap="xs" aria-busy="true" data-skeleton>
          <Skeleton height={16} width="40%" animate={false} />
          <Skeleton height={16} animate={false} />
          <Skeleton height={16} width="80%" animate={false} />
        </Stack>
      )
    case 'empty':
      return <Text c="var(--nm-text-muted)">{props.emptyText}</Text>
    case 'error': {
      // A failed request is a caution, not an alarm: red is reserved.
      const { Icon, word, bg, border, fg } = toneStyle('caution')
      return (
        <Group
          role="alert"
          justify="space-between"
          wrap="nowrap"
          p="sm"
          style={{ background: bg, border: `1px solid ${border}`, color: fg, borderRadius: 'var(--mantine-radius-default)' }}
        >
          <Group gap="xs" wrap="nowrap" align="flex-start">
            <Icon size={18} aria-hidden="true" />
            <Text inherit fw={600}>{word}</Text>
            <Text inherit>{props.errorText}</Text>
          </Group>
          {props.onRetry ? <Button variant="default" size="xs" onClick={props.onRetry}>Retry</Button> : null}
        </Group>
      )
    }
    case 'stale':
      return (
        <Stack gap="xs">
          <Text size="sm" c="var(--nm-text-muted)" role="status">{props.staleText}</Text>
          {props.children}
        </Stack>
      )
    case 'ready':
      return <>{props.children}</>
  }
}

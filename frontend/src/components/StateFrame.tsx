import { Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { toneStyle } from '../theme/tone'

// The wording of each non-ready state is the caller's: "no data yet" and
// "measured, nothing found" are different statements, and a failed request or
// stale data must always say so. The union makes each text required.
// `inline` lays the frame out on one line, for a bar: one skeleton line, the
// stale text before the content, a compact error.
export type StateFrameProps = { inline?: boolean } & (
  | { state: 'loading' | 'ready'; children: ReactNode }
  | { state: 'empty'; emptyText: string; children: ReactNode }
  | { state: 'error'; errorText: string; onRetry?: () => void; children: ReactNode }
  | { state: 'stale'; staleText: string; children: ReactNode }
)

export function StateFrame(props: StateFrameProps) {
  switch (props.state) {
    case 'loading':
      if (props.inline) {
        return (
          <span aria-busy="true" data-skeleton style={{ display: 'inline-block', width: 120 }}>
            <Skeleton height={16} animate={false} />
          </span>
        )
      }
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
          p={props.inline ? 4 : 'sm'}
          gap={props.inline ? 'xs' : undefined}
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
      if (props.inline) {
        return (
          <Group gap="xs" wrap="nowrap">
            <Text size="sm" c="var(--nm-text-muted)" role="status">{props.staleText}</Text>
            {props.children}
          </Group>
        )
      }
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

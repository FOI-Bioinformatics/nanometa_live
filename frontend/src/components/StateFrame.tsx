import { Alert, Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

export type FrameState = 'loading' | 'empty' | 'stale' | 'error' | 'ready'

type Props = {
  state: FrameState
  emptyText?: string
  errorText?: string
  staleText?: string
  onRetry?: () => void
  children: ReactNode
}

// One place for the four non-ready states. Wording is supplied by the caller:
// "no data yet" and "measured, nothing found" are different statements and
// must not share a default.
export function StateFrame({ state, emptyText, errorText, staleText, onRetry, children }: Props) {
  if (state === 'loading') {
    return (
      <Stack gap="xs" aria-busy="true" data-skeleton>
        <Skeleton height={16} width="40%" animate={false} />
        <Skeleton height={16} animate={false} />
        <Skeleton height={16} width="80%" animate={false} />
      </Stack>
    )
  }
  if (state === 'empty') {
    return <Text c="var(--nm-text-muted)">{emptyText}</Text>
  }
  if (state === 'error') {
    return (
      <Alert color="red" role="alert" styles={{ root: { background: 'var(--nm-tone-caution-bg)', color: 'var(--nm-tone-caution-fg)' } }}>
        <Group justify="space-between" wrap="nowrap">
          <Text inherit>{errorText}</Text>
          {onRetry ? <Button variant="default" size="xs" onClick={onRetry}>Retry</Button> : null}
        </Group>
      </Alert>
    )
  }
  if (state === 'stale') {
    return (
      <Stack gap="xs">
        {staleText ? <Text size="sm" c="var(--nm-text-muted)" role="status">{staleText}</Text> : null}
        {children}
      </Stack>
    )
  }
  return <>{children}</>
}

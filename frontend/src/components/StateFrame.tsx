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
  | { state: 'error'; errorText: string; onRetry?: () => void; retrying?: boolean; children: ReactNode }
  | { state: 'stale'; staleText: string; children: ReactNode }
)

/** The word that leads every stale mark. */
export const STALE_WORD = 'Not current'

/**
 * Data shown from an earlier answer must not look current: a caution with its
 * icon, the word and the caller's text, at body size or (lg) at the size of
 * the text it qualifies. It carries no role: the connection notice is the one
 * live region that announces a loss.
 */
export function StaleMark({ text, size = 'md' }: { text: string; size?: 'md' | 'lg' }) {
  const { Icon, bg, border, fg } = toneStyle('caution')
  return (
    <span
      data-stale-mark
      data-tone="caution"
      data-size={size}
      className="nm-stale-mark"
      style={{ background: bg, color: fg, borderColor: border, fontSize: size === 'lg' ? 18 : 14 }}
    >
      <Icon size={size === 'lg' ? 18 : 16} aria-hidden="true" />
      <strong>{STALE_WORD}</strong>
      {text ? <>{' '}<span>{text}</span></> : null}
    </span>
  )
}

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
          {props.onRetry ? (
            <Button variant="default" size="xs" onClick={props.onRetry} disabled={props.retrying === true}>
              {props.retrying ? 'Retrying' : 'Retry'}
            </Button>
          ) : null}
        </Group>
      )
    }
    case 'stale':
      if (props.inline) {
        return (
          <Group gap="xs" wrap="nowrap">
            <StaleMark text={props.staleText} />
            {props.children}
          </Group>
        )
      }
      return (
        <Stack gap="xs">
          <div><StaleMark text={props.staleText} /></div>
          {props.children}
        </Stack>
      )
    case 'ready':
      return <>{props.children}</>
  }
}

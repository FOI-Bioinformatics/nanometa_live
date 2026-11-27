import { Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

import { toneStyle } from '../theme/tone'
import { clock } from './format'

// The wording of each non-ready state is the caller's: "no data yet" and
// "measured, nothing found" are different statements, and a failed request or
// stale data must always say so. The union makes each text required.
// `inline` lays the frame out on one line, for a bar: one skeleton line, the
// stale text before the content, a compact error.
export type StateFrameProps = { inline?: boolean } & (
  | { state: 'loading' | 'ready'; children: ReactNode }
  | { state: 'empty'; emptyText: string; children: ReactNode }
  | { state: 'error'; errorText: string; onRetry?: () => void; retrying?: boolean; children: ReactNode }
  | { state: 'stale'; receivedAt: number; staleMark?: StaleMarkSize; children: ReactNode }
)

/**
 * prominent: the word and the caller's text, for page-level content and the
 * verdict strip. compact: an icon with the word as accessible name and
 * tooltip, for small items in the top bar.
 */
export type StaleMarkSize = 'prominent' | 'compact'

/** The word that leads every stale mark. */
export const STALE_WORD = 'Not current'

/**
 * What is shown of a query that is not current: null when it is current,
 * otherwise when the data shown was received (ms since the epoch, the
 * query's dataUpdatedAt).
 */
export type Stale = { receivedAt: number } | null

/** ", received HH:MM:SS" for a known time, else nothing. */
function receivedWords(receivedAt: number): string {
  return receivedAt > 0 ? `, received ${clock(receivedAt)}` : ''
}

/**
 * Data shown from an earlier answer must not look current: a caution with its
 * icon and the time that data was received ("Not current, received
 * HH:MM:SS", local 24-hour). Prominent (the default): the words, at body size
 * or (lg) at the size of the text it qualifies. Compact: the icon alone, named
 * and titled with the same words. It is never a live region: the connection
 * notice is the one that announces a loss, with the time of the last contact.
 */
export function StaleMark({ receivedAt, size = 'md', mark = 'prominent' }:
  { receivedAt: number; size?: 'md' | 'lg'; mark?: StaleMarkSize }) {
  const { Icon, bg, border, fg } = toneStyle('caution')
  const received = receivedWords(receivedAt)
  const words = `${STALE_WORD}${received}`
  if (mark === 'compact') {
    return (
      <span
        data-stale-mark
        data-tone="caution"
        data-size="compact"
        role="img"
        aria-label={words}
        title={words}
        className="nm-stale-mark nm-stale-mark-compact"
        style={{ background: bg, color: fg, borderColor: border }}
      >
        <Icon size={16} aria-hidden="true" />
      </span>
    )
  }
  return (
    <span
      data-stale-mark
      data-tone="caution"
      data-size={size}
      className="nm-stale-mark"
      style={{ background: bg, color: fg, borderColor: border, fontSize: size === 'lg' ? 18 : 14 }}
    >
      <Icon size={size === 'lg' ? 18 : 16} aria-hidden="true" />
      {/* One flex item for the whole phrase: the row's gap would otherwise
          stand between the word and its comma ("Not current , received"). */}
      <span><strong>{STALE_WORD}</strong>{received}</span>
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
      // Retry sits outside the alert, so its label changing does not change
      // (and re-announce) the alert's text.
      return (
        <Group gap="xs" wrap="nowrap" align="center">
          <Group
            role="alert"
            gap="xs"
            wrap="nowrap"
            align="flex-start"
            p={props.inline ? 4 : 'sm'}
            style={{ flex: 1, background: bg, border: `1px solid ${border}`, color: fg, borderRadius: 'var(--mantine-radius-default)' }}
          >
            {/* The icon and the word keep their size; only the text wraps. */}
            <Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
            <Text inherit fw={600} style={{ flex: 'none' }}>{word}</Text>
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
            <StaleMark receivedAt={props.receivedAt} mark={props.staleMark} />
            {props.children}
          </Group>
        )
      }
      return (
        <Stack gap="xs">
          <div><StaleMark receivedAt={props.receivedAt} mark={props.staleMark} /></div>
          {props.children}
        </Stack>
      )
    case 'ready':
      return <>{props.children}</>
  }
}

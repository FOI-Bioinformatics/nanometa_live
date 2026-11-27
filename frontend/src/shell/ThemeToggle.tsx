import { ActionIcon, useComputedColorScheme, useMantineColorScheme } from '@mantine/core'
import { IconMoon, IconSun } from '@tabler/icons-react'

export function ThemeToggle() {
  const { setColorScheme } = useMantineColorScheme()
  const current = useComputedColorScheme('light', { getInitialValueInEffect: false })
  const next = current === 'dark' ? 'light' : 'dark'
  const Icon = next === 'dark' ? IconMoon : IconSun
  return (
    <ActionIcon variant="default" size={32} aria-label={`Switch to the ${next} theme`} onClick={() => setColorScheme(next)}>
      <Icon size={18} aria-hidden="true" />
    </ActionIcon>
  )
}

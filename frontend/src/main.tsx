import '@fontsource-variable/inter'
import '@mantine/core/styles.css'
import './theme/global.css'

import { MantineProvider, Title } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createRootRoute, createRoute, createRouter, Outlet, RouterProvider } from '@tanstack/react-router'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { cssVariablesResolver, theme } from './theme/theme'

const rootRoute = createRootRoute({ component: Outlet })

// Placeholder route; the shell and the pages replace it in later tasks.
const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: () => <Title order={2}>Nanometa Live</Title>,
})

const router = createRouter({ routeTree: rootRoute.addChildren([indexRoute]), basepath: '/v2' })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}

const queryClient = new QueryClient()

const container = document.getElementById('root')
if (!container) throw new Error('The page has no #root element')

createRoot(container).render(
  <StrictMode>
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} defaultColorScheme="light">
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
)

import { createFileRoute, Outlet } from '@tanstack/react-router'

/** Macro section layout: /macro (overview and comparison) and /macro/$country (country dashboard). */
export const Route = createFileRoute('/macro')({
  component: MacroLayout,
})

function MacroLayout() {
  return <Outlet />
}

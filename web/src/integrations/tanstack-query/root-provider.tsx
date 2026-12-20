import { QueryClient } from '@tanstack/react-query'

export function getContext() {
  // 60 s: a remounted view (layout + tab both reading the company, hover preload then navigation) reuses the data
  // instead of refetching; queries that must stay fresher set their own staleTime / refetchInterval
  const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000 } } })

  return {
    queryClient,
  }
}
export default function TanstackQueryProvider() {}

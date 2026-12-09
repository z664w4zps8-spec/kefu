/** 全局搜索 Hook */

import { useQuery } from '@tanstack/react-query'
import { searchService } from '@/services/search.service'
import { useAuthStore } from '@/store/auth'

export function useGlobalSearch(query: string) {
  const userId = useAuthStore((s) => s.user?.id || 'anonymous')
  return useQuery({
    queryKey: ['global-search', query, userId],
    queryFn: () => searchService.searchAll(query, userId),
    enabled: query.trim().length > 0,
    staleTime: 30_000,
  })
}

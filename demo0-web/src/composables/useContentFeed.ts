import { contentApi } from '@/api'
import { usePagedList } from './usePagedList'
import type { ContentVO } from '@/types/models'

interface FeedCursor {
  pageCursor?: string
  score?: number
  offset?: number
}

interface FeedOptions {
  scene: 'recommend' | 'latest' | 'hot' | 'follow'
  contentType?: 1 | 2
  pageSize: number
}

export function useContentFeed(options: () => FeedOptions) {
  let feedSessionId: string | undefined
  const pager = usePagedList<ContentVO, FeedCursor>(async cursor => {
    const { scene, contentType, pageSize } = options()
    const sessionId = scene === 'hot' || scene === 'follow'
      ? undefined
      : (feedSessionId ??= crypto.randomUUID())
    const page = scene === 'follow'
      ? await contentApi.followFeed({ lastId: cursor?.score, offset: cursor?.offset, pageSize, contentType })
      : await contentApi.recommend({
          scene, contentType, pageSize,
          feedSessionId: sessionId, pageCursor: cursor?.pageCursor,
          lastScore: cursor?.score, offset: cursor?.offset,
        })
    let next: FeedCursor | undefined
    if (sessionId && page.hasMore && page.nextCursor && page.nextCursor !== cursor?.pageCursor) {
      next = { pageCursor: page.nextCursor }
    } else if (page.hasMore && typeof page.minScore === 'number'
      && (page.minScore !== cursor?.score || page.offset !== cursor?.offset)) {
      next = { score: page.minScore, offset: page.offset }
    }
    return { list: page.list ?? [], next }
  }, item => item.contentId)
  return {
    ...pager,
    reset() {
      feedSessionId = undefined
      return pager.reset()
    },
  }
}

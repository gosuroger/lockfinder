import type { Visit, VisitPage } from '../types'

export async function readCompleteHistory(
  userId: number,
  firstCursor: string,
  fetchPage: (cursor: string) => Promise<VisitPage>,
  onPage: (pageNumber: number) => void,
): Promise<VisitPage> {
  let cursor: string | null = firstCursor
  let latest: VisitPage | null = null
  const seen = new Set<string>()
  while (cursor) {
    if (seen.has(cursor)) throw new Error(`Powtarzający się kursor historii profilu ${userId}.`)
    seen.add(cursor)
    latest = await fetchPage(cursor)
    if (latest.userId !== userId) throw new Error('Odpowiedź historii dotyczy innego profilu.')
    onPage(seen.size)
    cursor = latest.nextCursor
  }
  if (!latest || !latest.complete) {
    throw new Error(`Nie udało się potwierdzić kompletności historii profilu ${userId}.`)
  }
  return latest
}

export function visitStatus(
  userId: number,
  roomId: number,
  visits: Record<number, VisitPage>,
): 'visited' | 'unknown' | 'not-visited' {
  const history = visits[userId]
  if (!history || !history.complete) return 'unknown'
  if (history.visits.some(visit => visit.roomId === roomId)) return 'visited'
  return 'not-visited'
}

export function unmatchedVisits(
  userIds: number[],
  visits: Record<number, VisitPage>,
): { userId: number; visit: Visit }[] {
  return userIds.flatMap(userId =>
    (visits[userId]?.visits ?? [])
      .filter(visit => visit.roomId === null)
      .map(visit => ({ userId, visit })),
  )
}

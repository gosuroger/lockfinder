export interface Room {
  id: number
  name: string
  rankingPosition: number | null
  listPosition: number
  city: string
  voivodeship: string | null
  company: string
  branch: string | null
  address: string | null
  thumbnailUrl: string | null
  url: string
  minPlayers: number | null
  maxPlayers: number | null
  rating: number | null
  reviewsCount: number | null
  inPreparation: boolean
}

export interface Friend {
  id: number
  name: string
  avatarUrl: string | null
  lastUsedAt: string
}

export interface Profile {
  id: number
  name: string
  avatar: string | null
  cursor: string
  visitsUrl: string
}

export interface Visit {
  roomId: number | null
  visitId: string | null
  roomName: string | null
  visitedAt: string | null
  company: string | null
  city: string | null
}

export interface VisitPage {
  userId: number
  complete: boolean
  entriesCount: number
  declaredEntriesCount: number
  uniqueRoomsCount: number
  unmatchedEntriesCount: number
  visits: Visit[]
  nextCursor: string | null
  warnings: string[]
}

export type VisitMode = 'none' | 'all' | 'unmatched' | 'everyone'
export type SortMode = 'rating' | 'reviews' | 'name'

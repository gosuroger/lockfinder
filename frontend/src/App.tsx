import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, Minus, Plus, RefreshCw, Search, Trash2, UserPlus, X } from 'lucide-react'
import { createSession, fetchProfile, fetchVisits } from './api/worker'
import { readCompleteHistory, unmatchedVisits, visitStatus } from './api/history'
import { VoivodeshipMap } from './components/VoivodeshipMap'
import { toggleVoivodeship } from './components/voivodeshipSelection'
import { appConfig } from './config/app.config'
import type { Friend, Room, SortMode, VisitMode, VisitPage } from './types'

const FRIENDS_KEY = 'lockfinder.friends.v1'

declare global {
  interface Window {
    turnstile?: {
      render: (element: HTMLElement, options: Record<string, unknown>) => string
      remove: (id: string) => void
    }
  }
}

function readFriends(): Friend[] {
  try {
    return JSON.parse(localStorage.getItem(FRIENDS_KEY) || '[]') as Friend[]
  } catch {
    return []
  }
}

function extractUserId(input: string): number | null {
  const text = input.trim()
  if (/^\d+$/.test(text)) return Number(text)
  try {
    const url = new URL(text)
    const match = url.pathname.match(/\/pl\/user\/(\d+)/)
    return match ? Number(match[1]) : null
  } catch {
    return null
  }
}

function normalizeText(text: string) {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
}

function Turnstile({ onToken }: { onToken: (token: string) => void }) {
  const container = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let widgetId: string | undefined
    const existing = document.querySelector<HTMLScriptElement>('script[data-turnstile]')
    if (!existing) {
      const script = document.createElement('script')
      script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js'
      script.async = true
      script.dataset.turnstile = 'true'
      document.head.appendChild(script)
    }
    const timer = window.setInterval(() => {
      const element = container.current
      if (window.turnstile && element) {
        window.clearInterval(timer)
        widgetId = window.turnstile.render(element, {
          sitekey: appConfig.turnstileSiteKey,
          callback: onToken,
          'expired-callback': () => onToken(''),
          'error-callback': () => onToken(''),
        })
      }
    }, 100)
    return () => {
      window.clearInterval(timer)
      if (widgetId) window.turnstile?.remove(widgetId)
    }
  }, [onToken])
  return appConfig.turnstileSiteKey ? <div id="turnstile-box" ref={container} /> : null
}

export default function App() {
  const [rooms, setRooms] = useState<Room[]>([])
  const [friends, setFriends] = useState<Friend[]>(readFriends)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [newProfile, setNewProfile] = useState('')
  const [profiles, setProfiles] = useState<Record<number, Friend>>({})
  const [visits, setVisits] = useState<Record<number, VisitPage>>({})
  const [sessionToken, setSessionToken] = useState('')
  const [turnstileToken, setTurnstileToken] = useState('')
  const [widgetGeneration, setWidgetGeneration] = useState(0)
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [analysisStarted, setAnalysisStarted] = useState(false)
  const [progress, setProgress] = useState('')
  const [error, setError] = useState('')
  const [lastRefresh, setLastRefresh] = useState<string | null>(null)
  const [refreshFailed, setRefreshFailed] = useState(false)
  const [mode, setMode] = useState<VisitMode>(appConfig.defaultVisitMode)
  const [sort, setSort] = useState<SortMode>(appConfig.defaultSort)
  const [voivodeships, setVoivodeships] = useState<string[]>([])
  const [company, setCompany] = useState('')
  const [companyCity, setCompanyCity] = useState('')
  const [query, setQuery] = useState('')
  const [playerFilter, setPlayerFilter] = useState(appConfig.playerFilterEnabledByDefault)
  const [manualPlayerCount, setManualPlayerCount] = useState<number | null>(null)
  const [includePreparation, setIncludePreparation] = useState(false)

  useEffect(() => {
    fetch(`${appConfig.basePath}data/rooms.json`)
      .then(response => response.ok ? response.json() : Promise.reject(new Error('Nie udało się pobrać bazy pokojów.')))
      .then(setRooms)
      .catch(e => setError(e instanceof Error ? e.message : 'Nie udało się pobrać bazy pokojów.'))
  }, [])

  useEffect(() => {
    localStorage.setItem(FRIENDS_KEY, JSON.stringify(friends))
  }, [friends])

  const playerCount = manualPlayerCount ?? selectedIds.length

  const saveFriend = (friend: Friend) => {
    setFriends(previous => {
      const byId = new Map(previous.map(item => [item.id, item]))
      byId.set(friend.id, friend)
      return [...byId.values()]
    })
  }

  const removeFriend = (id: number) => {
    setFriends(previous => previous.filter(friend => friend.id !== id))
    setSelectedIds(previous => previous.filter(selected => selected !== id))
  }

  const toggleFriend = (id: number) => {
    setSelectedIds(previous => previous.includes(id)
      ? previous.filter(selected => selected !== id)
      : previous.length < appConfig.maxProfiles ? [...previous, id] : previous)
  }

  const addProfile = () => {
    const id = extractUserId(newProfile)
    if (!id) {
      setError('Nie rozpoznano poprawnego identyfikatora profilu Lockme.')
      return
    }
    if (friends.some(friend => friend.id === id)) {
      if (selectedIds.length < appConfig.maxProfiles) setSelectedIds(previous => [...new Set([...previous, id])])
      setNewProfile('')
      setError('')
      return
    }
    const friend: Friend = { id, name: `Profil ${id}`, avatarUrl: null, lastUsedAt: new Date().toISOString() }
    saveFriend(friend)
    setSelectedIds(previous => previous.length < appConfig.maxProfiles ? [...previous, id] : previous)
    setNewProfile('')
    setError('')
  }

  const fetchOneHistory = (userId: number, token: string, cursor: string) =>
    readCompleteHistory(userId, cursor, next => fetchVisits(userId, token, next),
      page => setProgress(`Pobieranie historii ${userId}: strona ${page}`))

  const analyze = async () => {
    if (!selectedIds.length || isAnalyzing) return
    if (!turnstileToken) {
      setError('Dokończ weryfikację Turnstile.')
      return
    }
    setError('')
    setIsAnalyzing(true)
    setProgress('Tworzenie sesji analizy...')
    try {
      const session = await createSession(selectedIds, turnstileToken)
      setSessionToken(session.sessionToken)
      const nextVisits: Record<number, VisitPage> = {}
      for (let index = 0; index < selectedIds.length; index += 1) {
        const userId = selectedIds[index]
        setProgress(`Pobieranie profilu ${index + 1}/${selectedIds.length}`)
        const profile = await fetchProfile(userId, session.sessionToken)
        const friend: Friend = { id: userId, name: profile.name, avatarUrl: profile.avatar, lastUsedAt: new Date().toISOString() }
        saveFriend(friend)
        setProfiles(previous => ({ ...previous, [userId]: friend }))
        nextVisits[userId] = await fetchOneHistory(userId, session.sessionToken, profile.cursor)
      }
      setVisits(nextVisits)
      setRefreshFailed(false)
      setLastRefresh(new Date().toLocaleString('pl-PL'))
      setAnalysisStarted(true)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Nie udało się przeprowadzić analizy.')
      setAnalysisStarted(false)
    } finally {
      setIsAnalyzing(false)
      setProgress('')
      setTurnstileToken('')
      setWidgetGeneration(previous => previous + 1)
    }
  }

  const refresh = async () => {
    if (!sessionToken || isRefreshing || !selectedIds.length) return
    setIsRefreshing(true)
    setError('')
    try {
      const nextVisits: Record<number, VisitPage> = {}
      for (let index = 0; index < selectedIds.length; index += 1) {
        const userId = selectedIds[index]
        const profile = await fetchProfile(userId, sessionToken)
        nextVisits[userId] = await fetchOneHistory(userId, sessionToken, profile.cursor)
      }
      setVisits(nextVisits)
      setRefreshFailed(false)
      setLastRefresh(new Date().toLocaleString('pl-PL'))
    } catch (e) {
      setRefreshFailed(true)
      setError(e instanceof Error ? e.message : 'Nie udało się odświeżyć historii.')
    } finally {
      setIsRefreshing(false)
      setProgress('')
    }
  }

  const companyOptions = useMemo(() =>
    [...new Map(rooms
      .filter(room => !voivodeships.length || (room.voivodeship !== null && voivodeships.includes(room.voivodeship)))
      .map(room => [
      JSON.stringify([room.company, room.city]),
      { company: room.company, city: room.city },
    ])).entries()].sort(([, a], [, b]) =>
      a.company.localeCompare(b.company, 'pl') || a.city.localeCompare(b.city, 'pl')),
  [rooms, voivodeships])

  const visitedRoomIds = useMemo(() => {
    const map = new Map<number, Set<number>>()
    selectedIds.forEach(userId => {
      visits[userId]?.visits.forEach(visit => {
        if (visit.roomId !== null) {
          if (!map.has(visit.roomId)) map.set(visit.roomId, new Set())
          map.get(visit.roomId)?.add(userId)
        }
      })
    })
    return map
  }, [selectedIds, visits])

  const hasCompleteHistory = !refreshFailed && selectedIds.length > 0 && selectedIds.every(id => visits[id]?.complete)
  const unmatchedCount = hasCompleteHistory
    ? selectedIds.reduce((total, id) => total + visits[id].unmatchedEntriesCount, 0)
    : 0
  const excludedVisits = useMemo(
    () => hasCompleteHistory ? unmatchedVisits(selectedIds, visits) : [],
    [hasCompleteHistory, selectedIds, visits],
  )

  const filteredRooms = useMemo(() => {
    if (!hasCompleteHistory) return []
    const normalizedQuery = normalizeText(query)
    const results = rooms.filter(room => {
      if (!includePreparation && room.inPreparation) return false
      if (voivodeships.length && (!room.voivodeship || !voivodeships.includes(room.voivodeship))) return false
      if (company && room.company !== company) return false
      if (companyCity && room.city !== companyCity) return false
      if (playerFilter) {
        if (room.minPlayers !== null && playerCount < room.minPlayers) return false
        if (room.maxPlayers !== null && playerCount > room.maxPlayers) return false
      }
      if (normalizedQuery) {
        const haystack = normalizeText([room.name, room.company, room.city, room.address, room.branch].filter(Boolean).join(' '))
        if (!haystack.includes(normalizedQuery)) return false
      }
      if (analysisStarted && hasCompleteHistory) {
        const visited = visitedRoomIds.get(room.id)?.size || 0
        if (mode === 'none' && visited !== 0) return false
        if (mode === 'everyone' && visited !== selectedIds.length) return false
      }
      return true
    })
    return results.sort((a, b) => {
      if (sort === 'name') return a.name.localeCompare(b.name, 'pl')
      if (sort === 'reviews') return (b.reviewsCount ?? -1) - (a.reviewsCount ?? -1)
      return (b.rating ?? -1) - (a.rating ?? -1) || a.listPosition - b.listPosition
    })
  }, [rooms, includePreparation, voivodeships, company, companyCity, playerFilter, playerCount, query, analysisStarted, hasCompleteHistory, visitedRoomIds, mode, selectedIds.length, sort])

  const unvisitedCount = useMemo(() => {
    if (!analysisStarted || !hasCompleteHistory) return null
    return rooms.filter(room => (visitedRoomIds.get(room.id)?.size || 0) === 0).length
  }, [rooms, analysisStarted, hasCompleteHistory, visitedRoomIds])

  const clearFilters = () => {
    setVoivodeships([])
    setCompany('')
    setCompanyCity('')
    setQuery('')
    setMode('none')
    setSort(appConfig.defaultSort)
    setPlayerFilter(appConfig.playerFilterEnabledByDefault)
    setManualPlayerCount(null)
    setIncludePreparation(false)
  }

  const startNewGroup = () => {
    setAnalysisStarted(false)
    setSelectedIds([])
    setNewProfile('')
    setProfiles({})
    setVisits({})
    setSessionToken('')
    setTurnstileToken('')
    setWidgetGeneration(previous => previous + 1)
    setProgress('')
    setError('')
    setLastRefresh(null)
    setRefreshFailed(false)
    clearFilters()
  }

  const selectedFriends = selectedIds.map(id => profiles[id] || friends.find(friend => friend.id === id)).filter((friend): friend is Friend => Boolean(friend))

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark">LF</span><span>LockFinder</span></div>
        {analysisStarted && (
          <div className="group-actions">
            <div className="avatar-row">
              {selectedFriends.map(friend => <span key={friend.id} className="avatar" title={friend.name}>{friend.avatarUrl ? <img src={friend.avatarUrl} alt="" /> : friend.name.slice(0, 1)}</span>)}
            </div>
            <button className="icon-button" title="Odśwież historie wizyt" onClick={refresh} disabled={isRefreshing || isAnalyzing}>
              <RefreshCw size={18} className={isRefreshing ? 'spinning' : ''} />
            </button>
            <button className="secondary-button" onClick={() => setAnalysisStarted(false)} disabled={isRefreshing}>Edytuj grupę</button>
            <button className="secondary-button" onClick={startNewGroup} disabled={isRefreshing}>Nowa grupa</button>
          </div>
        )}
      </header>

      {!analysisStarted ? (
        <section className="setup-panel">
          <div className="setup-heading">
            <p className="eyebrow">Plan wspólnej gry</p>
            <h1>Wybierz znajomych</h1>
            <p>Znajdź pokoje, w których żadna osoba z tej grupy jeszcze nie była.</p>
          </div>
          <div className="friend-grid">
            {friends.map(friend => (
              <div className={`friend-card ${selectedIds.includes(friend.id) ? 'selected' : ''}`} key={friend.id}>
                <button className="friend-select" onClick={() => toggleFriend(friend.id)}>
                  <span className="friend-avatar">{friend.avatarUrl ? <img src={friend.avatarUrl} alt="" /> : friend.name.slice(0, 1)}</span>
                  <span>{friend.name}</span>
                  {selectedIds.includes(friend.id) && <Check size={16} />}
                </button>
                <button className="remove-button" title="Usuń z książki" onClick={() => removeFriend(friend.id)}><Trash2 size={14} /></button>
              </div>
            ))}
          </div>
          <div className="add-row">
            <div className="input-wrap"><UserPlus size={18} /><input value={newProfile} onChange={event => setNewProfile(event.target.value)} onKeyDown={event => event.key === 'Enter' && addProfile()} placeholder="ID lub link profilu Lockme" /></div>
            <button className="secondary-button" onClick={addProfile}>Dodaj</button>
            <span className="counter-label">{selectedIds.length}/{appConfig.maxProfiles}</span>
          </div>
          {appConfig.turnstileSiteKey && <Turnstile key={widgetGeneration} onToken={setTurnstileToken} />}
          {error && <div className="error-banner">{error}</div>}
          {isAnalyzing ? <div className="progress-banner"><span className="spinner" />{progress}</div> : (
            <button className="primary-button" disabled={!selectedIds.length} onClick={analyze}>Analizuj grupę</button>
          )}
        </section>
      ) : (
        <section className={`content-layout ${mode === 'unmatched' ? 'content-layout-full' : ''}`}>
          {mode !== 'unmatched' && (
          <aside className="filters">
            <div className="filter-header"><h2>Filtry</h2><button onClick={clearFilters}>Wyczyść</button></div>
            <label className="search-box"><Search size={17} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Szukaj pokoju..." /></label>
            <div className="filter-section">
              <h3>Lokalizacja</h3>
              <button className={`filter-chip ${!voivodeships.length ? 'active' : ''}`} onClick={() => setVoivodeships([])}>Cała Polska</button>
              <VoivodeshipMap selected={voivodeships} onToggle={voivodeship => setVoivodeships(previous =>
                toggleVoivodeship(previous, voivodeship))} />
            </div>
            <div className="filter-section">
              <h3>Operator</h3>
              <select value={companyCity ? JSON.stringify([company, companyCity]) : company ? '__all_cities__' : ''} onChange={event => {
                const selected = companyOptions.find(([value]) => value === event.target.value)?.[1]
                setCompany(selected?.company ?? '')
                setCompanyCity(selected?.city ?? '')
              }}><option value="">Wszyscy operatorzy</option>{company && !companyCity && <option value="__all_cities__">{company} - wszystkie miasta</option>}{company && companyCity && !companyOptions.some(([value]) => value === JSON.stringify([company, companyCity])) && <option value={JSON.stringify([company, companyCity])}>{company} - {companyCity} (poza wybraną lokalizacją)</option>}{companyOptions.map(([value, option]) => <option key={value} value={value}>{option.company} - {option.city}</option>)}</select>
              {company && <button className="active-tag" onClick={() => { setCompany(''); setCompanyCity('') }}>{company}{companyCity ? ` - ${companyCity}` : ''}<X size={14} /></button>}
            </div>
            <div className="filter-section">
              <h3>Gracze</h3>
              <label className="toggle-row"><input type="checkbox" checked={playerFilter} onChange={event => setPlayerFilter(event.target.checked)} /><span>Dopasuj do liczby graczy</span></label>
              <div className="stepper"><button onClick={() => setManualPlayerCount(Math.max(1, playerCount - 1))} disabled={!playerFilter}><Minus size={15} /></button><strong>{playerCount}</strong><button onClick={() => setManualPlayerCount(Math.min(appConfig.maxProfiles + 20, playerCount + 1))} disabled={!playerFilter}><Plus size={15} /></button></div>
            </div>
            <div className="filter-section">
              <label className="toggle-row"><input type="checkbox" checked={includePreparation} onChange={event => setIncludePreparation(event.target.checked)} /><span>Uwzględnij pokoje w przygotowaniu</span></label>
            </div>
          </aside>
          )}

          <div className="results">
            {error && <div className="error-banner">{error}</div>}
            {!hasCompleteHistory && <div className="warning-banner">Historia nie jest jeszcze potwierdzona jako kompletna. Wyniki nie są prezentowane jako kompletne.</div>}
            {unmatchedCount > 0 && <div className="warning-banner" role="status">Porównanie uwzględnia wyłącznie wizyty z ID pokoju. Pominięto {unmatchedCount} wpisów bez ID; znajdziesz je w zakładce „Niewzięte pod uwagę”. Nie można wykluczyć, że niektóre dotyczą pokoi z rankingu.</div>}
            <div className="results-summary">
              <div>
                <p className="eyebrow">Wyniki</p>
                <h1>{unvisitedCount === null ? 'Brak wyników' : `${unvisitedCount} pokoi bez wizyty grupy`}</h1>
              </div>
              {mode !== 'unmatched' && <div className="sort-control"><select value={sort} onChange={event => setSort(event.target.value as SortMode)}><option value="rating">Ocena malejąco</option><option value="reviews">Opinie malejąco</option><option value="name">Nazwa A–Z</option></select></div>}
            </div>
            <div className="mode-tabs">
              <button className={mode === 'none' ? 'active' : ''} onClick={() => setMode('none')}>Nieodwiedzone</button>
              <button className={mode === 'all' ? 'active' : ''} onClick={() => setMode('all')}>Pokaż wszystkie</button>
              <button className={mode === 'unmatched' ? 'active' : ''} onClick={() => setMode('unmatched')}>Niewzięte pod uwagę ({unmatchedCount})</button>
              <button className={mode === 'everyone' ? 'active' : ''} onClick={() => setMode('everyone')}>Wszyscy byli</button>
            </div>
            <p className="result-count">{mode === 'unmatched' ? `${excludedVisits.length} wpisów bez ID pokoju` : `${filteredRooms.length} pasujących pokoi`}</p>
            {lastRefresh && <p className="refresh-time">Ostatnie odświeżenie: {lastRefresh}</p>}
            {mode === 'unmatched' ? (
              <div className="room-list">
                <p className="excluded-description">Wpisy bez ID pokoju nie są uwzględniane w porównaniu. Filtry rankingu nie dotyczą tej listy.</p>
                {hasCompleteHistory && excludedVisits.length === 0 && <p className="excluded-description">Brak wpisów bez ID pokoju.</p>}
                {excludedVisits.map(({ userId, visit }, index) => {
                  const friend = profiles[userId] || friends.find(item => item.id === userId)
                  return (
                    <article className="excluded-row" key={`${userId}-${visit.visitId ?? index}`}>
                      <div className="room-main">
                        {visit.roomName !== null && <span className="room-name">{visit.roomName}</span>}
                        {visit.company !== null && <span className="excluded-company">{visit.company}</span>}
                        {visit.city !== null && <span className="room-location">{visit.city}</span>}
                        {visit.roomName === null && visit.company === null && visit.city === null && <span className="room-location">Brak danych o pokoju</span>}
                      </div>
                      <span className="excluded-profile">Historia: {friend?.name || `Profil ${userId}`}</span>
                    </article>
                  )
                })}
              </div>
            ) : (
            <div className="room-list">
              {filteredRooms.map(room => {
                const visitedBy = visitedRoomIds.get(room.id)
                const visitedCount = visitedBy?.size || 0
                const capacity = room.minPlayers !== null && room.maxPlayers !== null ? `${room.minPlayers}–${room.maxPlayers} osób` : room.maxPlayers !== null ? `Maks. ${room.maxPlayers} osób` : 'Pojemność nieznana'
                return (
                  <article className="room-row" key={room.id}>
                    {room.thumbnailUrl ? <img className="room-thumb" src={room.thumbnailUrl} alt="" loading="lazy" /> : <div className="room-thumb placeholder" />}
                    <div className="room-main">
                      <a className="room-name" href={room.url} target="_blank" rel="noreferrer">{room.name}</a>
                      <button className="company-link" onClick={() => { setCompany(room.company); setCompanyCity(''); setVoivodeships([]) }}>{room.company}</button>
                      <span className="room-location">{room.city}{room.address ? ` · ${room.address}` : ''}</span>
                    </div>
                    <div className="room-meta">
                      <span className="rating">{room.rating !== null ? `${room.rating.toFixed(1)}★` : 'Brak oceny'}</span>
                      <span>{room.reviewsCount !== null ? `${room.reviewsCount} opinii` : 'Brak opinii'}</span>
                      <span>{capacity}</span>
                    </div>
                    <div className="visit-status">
                      {mode === 'none' ? (
                        <span className="nobody"><Check size={16} /> Nikt nie był</span>
                      ) : (
                        <>
                          <div className="mini-avatars">{selectedIds.map(id => {
                            const status = visitStatus(id, room.id, visits)
                            const friend = profiles[id] || friends.find(item => item.id === id)
                            const label = status === 'visited' ? 'odwiedził' : status === 'unknown' ? 'brak kompletnej historii' : 'nie odwiedził'
                            return <span key={id} className={`mini-avatar ${status === 'visited' ? 'visited' : status === 'unknown' ? 'unknown' : 'clean'}`} title={`${friend?.name || `Profil ${id}`}: ${label}`} aria-label={`${friend?.name || `Profil ${id}`}: ${label}`}>{friend?.avatarUrl ? <img src={friend.avatarUrl} alt="" /> : (friend?.name || '?').slice(0, 1)}{status === 'visited' ? <X size={10} /> : status === 'unknown' ? <Minus size={10} /> : <Check size={10} />}</span>
                          })}</div>
                          <span>{visitedCount}/{selectedIds.length} odwiedziło</span>
                        </>
                      )}
                      {room.inPreparation && <span className="preparation">W przygotowaniu</span>}
                    </div>
                  </article>
                )
              })}
            </div>
            )}
          </div>
        </section>
      )}
    </main>
  )
}

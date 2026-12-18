import assert from 'node:assert/strict'
import test from 'node:test'
import { readCompleteHistory, unmatchedVisits, visitStatus } from '../src/api/history.ts'

const page = (overrides = {}) => ({
  userId: 12, complete: false, entriesCount: 0, declaredEntriesCount: 2,
  uniqueRoomsCount: 0, unmatchedEntriesCount: 0, visits: [], nextCursor: null,
  warnings: [], ...overrides,
})

test('ostatnia narastająca strona zastępuje wcześniejszą', async () => {
  const pages = {
    first: page({ visits: [{ roomId: 1 }], nextCursor: 'second' }),
    second: page({ complete: true, visits: [{ roomId: 1 }, { roomId: 2 }] }),
  }
  const progress = []
  const result = await readCompleteHistory(12, 'first', async cursor => pages[cursor], n => progress.push(n))
  assert.deepEqual(result.visits.map(visit => visit.roomId), [1, 2])
  assert.deepEqual(progress, [1, 2])
})

test('niepełna historia nie daje wyniku; nierozpoznany wpis pozostaje niepewny', async () => {
  await assert.rejects(readCompleteHistory(12, 'first', async () => page(), () => {}), /kompletności/)
  const result = await readCompleteHistory(12, 'first', async () => page({ complete: true, unmatchedEntriesCount: 1 }), () => {})
  assert.equal(result.unmatchedEntriesCount, 1)
})

test('status porównuje ID i pomija wpisy bez ID, ale wymaga kompletnej historii', () => {
  const histories = {
    12: page({ complete: true, unmatchedEntriesCount: 1, visits: [{ roomId: 1 }, { roomId: null }] }),
    13: page({ complete: true, visits: [{ roomId: 2 }] }),
    14: page({ complete: false, visits: [{ roomId: 1 }] }),
  }
  assert.equal(visitStatus(12, 1, histories), 'visited')
  assert.equal(visitStatus(12, 2, histories), 'not-visited')
  assert.equal(visitStatus(13, 1, histories), 'not-visited')
  assert.equal(visitStatus(13, 2, histories), 'visited')
  assert.equal(visitStatus(14, 1, histories), 'unknown')
  assert.equal(visitStatus(15, 1, histories), 'unknown')
})

test('odrzuca powtórzony kursor i obcy profil', async () => {
  await assert.rejects(readCompleteHistory(12, 'first', async () => page({ nextCursor: 'first' }), () => {}), /Powtarzający/)
  await assert.rejects(readCompleteHistory(12, 'first', async () => page({ userId: 13 }), () => {}), /innego profilu/)
})

test('lista wykluczonych zawiera tylko wpisy bez ID wybranych osób', () => {
  const unnamed = { roomId: null, roomName: null, company: null, city: null, visitId: 'v1' }
  const named = { roomId: null, roomName: 'Pokój testowy', company: 'Operator', city: 'Miasto', visitId: 'v2' }
  const histories = {
    12: page({ complete: true, visits: [unnamed, { roomId: 123 }] }),
    13: page({ complete: true, visits: [named] }),
    14: page({ complete: true, visits: [{ roomId: null, visitId: 'v3' }] }),
  }
  assert.deepEqual(unmatchedVisits([12, 13], histories), [
    { userId: 12, visit: unnamed },
    { userId: 13, visit: named },
  ])
  assert.deepEqual(unmatchedVisits([15], histories), [])
  assert.deepEqual(unmatchedVisits([13], { 13: page({ complete: true, visits: [] }) }), [])
})

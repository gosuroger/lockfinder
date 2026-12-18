import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { toggleVoivodeship } from '../src/components/voivodeshipSelection.ts'

const map = JSON.parse(await readFile(new URL('../src/voivodeship-map.json', import.meta.url), 'utf8'))
const rooms = JSON.parse(await readFile(new URL('../../data/rooms.json', import.meta.url), 'utf8'))

test('mapa obejmuje wszystkie województwa z rankingu i 18 stolic', () => {
  const names = new Set(map.regions.map(region => region.name))
  assert.equal(names.size, 16)
  for (const room of rooms) {
    if (room.voivodeship !== null) assert.ok(names.has(room.voivodeship), room.voivodeship)
  }
  assert.equal(map.regions.flatMap(region => region.capitals).length, 18)
  assert.equal(map.regions.find(region => region.name === 'Lubuskie').capitals.length, 2)
  assert.equal(map.regions.find(region => region.name === 'Kujawsko-Pomorskie').capitals.length, 2)
  for (const region of map.regions) {
    assert.match(region.path, /^M[\d.,LZ]+$/)
    assert.ok(region.capitals.every(capital => Number.isFinite(capital.x) && Number.isFinite(capital.y)))
  }
})

test('wybór zachowuje pozostałe regiony i ponownie odznacza wybrany', () => {
  const first = toggleVoivodeship([], 'Pomorskie')
  const both = toggleVoivodeship(first, 'Śląskie')
  assert.deepEqual(first, ['Pomorskie'])
  assert.deepEqual(both, ['Pomorskie', 'Śląskie'])
  assert.deepEqual(toggleVoivodeship(both, 'Pomorskie'), ['Śląskie'])
  assert.deepEqual(toggleVoivodeship(first, 'Pomorskie'), [])
})

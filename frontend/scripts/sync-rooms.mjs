import { copyFile, mkdir } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const source = new URL('../../data/', import.meta.url)
const target = new URL('../public/data/', import.meta.url)

await mkdir(fileURLToPath(target), { recursive: true })
for (const name of ['rooms.json', 'rooms-meta.json']) {
  await copyFile(new URL(name, source), new URL(name, target))
}

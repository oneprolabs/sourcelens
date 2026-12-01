import { readFile, writeFile } from 'node:fs/promises'

const directory = new URL('./', import.meta.url)
const output = new URL('prototype-progress.html', directory)
const groups = ['用户端', '租户管理', '平台控制台']
const statuses = ['局部', '待核', '验收通过']
const idPattern = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const checkCount = 6
const files = [
  'prototype-pages.js',
  'prototype-acceptance-checks.js',
  'prototype-progress.js'
]
const args = process.argv.slice(2)
const checkOnly = args.length === 1 && args[0] === '--check'
if (args.length && !checkOnly) throw new Error('Usage: node docs/build-prototype-progress.mjs [--check]')

const read = (file) => readFile(new URL(file, directory), 'utf8')
const [original, matrix, ...scripts] = await Promise.all([
  readFile(output, 'utf8'),
  read('prototype-acceptance-matrix.md'),
  ...files.map(read)
])

function readData(source, name) {
  const declaration = `window.${name} =`
  const text = source.replace(/^(?:\s*\/\/[^\n]*\n)*/, '').trim()
  if (!text.startsWith(declaration)) throw new Error(`Expected ${declaration}`)
  return JSON.parse(text.slice(declaration.length))
}

function readMatrix(source) {
  const entries = new Map()
  let group
  for (const line of source.split(/\r?\n/)) {
    if (line.startsWith('## ')) {
      group = groups.find((name) => line.startsWith(`## ${name}（`))
    }
    if (!group || !line.startsWith('| ')) continue
    const [, label, , , status] = line.split('|').map((cell) => cell.trim())
    if (label === '原型 ID / 页面') continue
    const id = label.split(/\s+/, 1)[0]
    if (!idPattern.test(id) || !statuses.includes(status)) {
      throw new Error(`Invalid acceptance matrix row: ${line}`)
    }
    if (entries.has(id)) throw new Error(`Duplicate matrix page ID: ${id}`)
    entries.set(id, { group, status })
  }
  return entries
}

function validatePages(pages, matrixEntries) {
  if (!Array.isArray(pages) || !pages.length) throw new Error('Expected a nonempty page list')
  const ids = new Set()
  for (const page of pages) {
    const id = page?.id
    if (typeof id !== 'string' || !idPattern.test(id)) throw new Error(`Invalid page ID: ${id}`)
    if (ids.has(id)) throw new Error(`Duplicate page ID: ${id}`)
    const entry = matrixEntries.get(id)
    if (!entry) throw new Error(`Unknown page ID: ${id}`)
    if (page.group !== entry.group) throw new Error(`Incorrect group for page: ${id}`)
    for (const field of ['name', 'route', 'current', 'evidence', 'todo']) {
      if (typeof page[field] !== 'string' || !page[field].trim()) {
        throw new Error(`Page ${id}: expected a nonempty ${field} string`)
      }
    }
    if (typeof page.priority !== 'boolean' || ('new' in page && typeof page.new !== 'boolean')) {
      throw new Error(`Page ${id}: priority and new flags must be booleans`)
    }
    ids.add(id)
  }
  for (const id of matrixEntries.keys()) {
    if (!ids.has(id)) throw new Error(`Missing page ID: ${id}`)
  }
  return ids
}

function validateChecks(evidence, pageIds) {
  if (!Array.isArray(evidence)) throw new Error('Expected evidence entries as [page ID, checks] pairs')
  const seen = new Set()
  for (const pair of evidence) {
    if (!Array.isArray(pair) || pair.length !== 2) throw new Error('Invalid evidence entry')
    const [id, checks] = pair
    if (!pageIds.has(id)) throw new Error(`Unknown evidence page ID: ${id}`)
    if (seen.has(id)) throw new Error(`Duplicate evidence page ID: ${id}`)
    seen.add(id)
    if (!Array.isArray(checks) || checks.length !== checkCount) {
      throw new Error(`Evidence for ${id}: expected ${checkCount} checks`)
    }
    for (const [index, entry] of checks.entries()) {
      const context = `Evidence for ${id}, check ${index + 1}`
      if (!entry || Array.isArray(entry) || typeof entry !== 'object') {
        throw new Error(`${context}: expected an object`)
      }
      if (typeof entry.done !== 'boolean') throw new Error(`${context}: done must be a boolean`)
      if (typeof entry.evidence !== 'string' || Object.keys(entry).length !== 2) {
        throw new Error(`${context}: expected done and an evidence string`)
      }
      if (entry.done && !entry.evidence.trim()) throw new Error(`${context}: verified check needs evidence`)
    }
  }
  for (const id of pageIds) {
    if (!seen.has(id)) throw new Error(`Missing evidence for page: ${id}`)
  }
}

const matrixEntries = readMatrix(matrix)
const pageIds = validatePages(readData(scripts[0], 'prototypePages'), matrixEntries)
validateChecks(readData(scripts[1], 'prototypeAcceptanceChecks'), pageIds)
const pageStatuses = Object.fromEntries([...pageIds].map((id) => [id, matrixEntries.get(id).status]))
scripts[0] = `${scripts[0].trimEnd()}\nwindow.prototypePageStatuses = ${JSON.stringify(pageStatuses)}\n`

let html = original
for (const [index, file] of files.entries()) {
  const start = `<!-- embedded-script:${file}:start -->`
  const end = `<!-- embedded-script:${file}:end -->`
  const first = html.indexOf(start)
  const last = html.indexOf(end)
  if (first < 0 || last < first || html.indexOf(start, first + 1) !== -1 || html.indexOf(end, last + 1) !== -1) {
    throw new Error(`Missing, misplaced or duplicate script markers: ${file}`)
  }
  const script = scripts[index].replace(/<\/script/gi, '<\\/script')
  html = `${html.slice(0, first + start.length)}\n  <script>\n${script}</script>\n  ${html.slice(last)}`
}
if (checkOnly && html !== original) {
  console.error('prototype-progress.html is out of date; run node docs/build-prototype-progress.mjs')
  process.exitCode = 1
} else if (!checkOnly && html !== original) {
  await writeFile(output, html)
}

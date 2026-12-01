import { readFile } from 'node:fs/promises'
import { setTimeout } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { preview } from 'vite'

const { values } = parseArgs({
  options: {
    dir: { type: 'string', default: 'dist' },
    host: { type: 'string', default: '127.0.0.1' },
    port: { type: 'string', default: '4178' }
  }
})
const root = fileURLToPath(new URL('../', import.meta.url))
const slug = 'qa-acceptance'
const emptySlug = 'qa-acceptance-empty'
const listPath = `/api/lens/public/assistants/${slug}/qa/`
const emptyListPath = `/api/lens/public/assistants/${emptySlug}/qa/`
const detailPath = /^\/api\/lens\/public\/qa\/qa-acceptance-(\d{2})\/$/
const pdfRoute = '/api/qa-acceptance-fixtures/fixture-review.pdf'
const pdf = await readFile(
  new URL('./fixtures/public-qa-review.pdf', import.meta.url)
)
const pdfFile = {
  uuid: 'qa-acceptance-pdf',
  filename: 'fixture-review.pdf',
  content_type: 'application/pdf',
  byte_size: pdf.length,
  url: pdfRoute
}
const retryTerm = 'qa-retry'
const retryCookie = 'sl_qa_acceptance_retry'
const copy = {
  zh: ['验收文档助手', '验收问题', '这条合成问答用于检查搜索、续载与读屏。'],
  en: [
    'Acceptance Docs',
    'Acceptance question',
    'A sample answer for checking search, pagination, and screen readers.'
  ],
  es: [
    'Documentos de prueba',
    'Pregunta de prueba',
    'Una respuesta de prueba para comprobar la búsqueda, la paginación y el lector de pantalla.'
  ]
}

function sendJson(res, status, body) {
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store'
  })
  res.end(JSON.stringify(body))
}

async function serveFixture(req, res, next) {
  const url = new URL(req.url, 'http://localhost')
  if (url.pathname === '/runtime-config.js') {
    res.writeHead(200, { 'Content-Type': 'text/javascript; charset=utf-8' })
    res.end('window.__SOURCELENS_CONFIG__ = { turnstileEnabled: false };')
    return
  }
  if (!url.pathname.startsWith('/api/')) return next()
  if (req.method === 'GET' && url.pathname === pdfRoute) {
    res.writeHead(200, {
      'Content-Type': 'application/pdf',
      'Content-Length': pdf.length,
      'Cache-Control': 'no-store'
    })
    res.end(pdf)
    return
  }
  const detail = url.pathname.match(detailPath)
  const emptyList = url.pathname === emptyListPath
  if (
    req.method !== 'GET' ||
    (url.pathname !== listPath && !emptyList && !detail)
  ) {
    return sendJson(res, 404, { code: 'NOT_FOUND' })
  }

  const requestedLanguage = req.headers['accept-language']?.slice(0, 2)
  const language = Object.hasOwn(copy, requestedLanguage)
    ? requestedLanguage
    : 'en'
  const [name, title, answer] = copy[language]
  if (emptyList) {
    return sendJson(res, 200, {
      assistant: { name, slug: emptySlug, list_is_public: true },
      total: 0,
      next_offset: null,
      results: []
    })
  }
  const records = Array.from({ length: 45 }, (_, index) => {
    const number = String(index + 1).padStart(2, '0')
    const answerLanguage = index === 21 ? 'es' : language
    const contentLanguage = { zh: 'zh-CN', en: 'en-US', es: 'es' }
    return {
      token: `${slug}-${number}`,
      title: `${title} #${number}${index === 0 ? ` (${retryTerm})` : ''}`,
      answer_snippet: index === 21 ? copy.es[2] : answer,
      content_language: index === 22 ? '' : contentLanguage[answerLanguage],
      view_count: index + 1,
      published_at: '2026-12-01T08:00:00Z'
    }
  })
  if (detail) {
    const record = records[Number(detail[1]) - 1]
    if (!record) return sendJson(res, 404, { code: 'NOT_FOUND' })
    return sendJson(res, 200, {
      ...record,
      question: record.title,
      answer: record.answer_snippet,
      assistant_name: name,
      assistant_slug: slug,
      access_policy: 'public',
      is_listed: true,
      ...(detail[1] === '24' && { output_files: [pdfFile] })
    })
  }

  const term = (url.searchParams.get('search') || '').trim().toLowerCase()
  const offset = Math.max(
    0,
    Number.parseInt(url.searchParams.get('offset'), 10) || 0
  )
  const limit = Math.min(
    20,
    Math.max(1, Number.parseInt(url.searchParams.get('limit'), 10) || 20)
  )
  const retried = req.headers.cookie?.split('; ').includes(`${retryCookie}=1`)
  await setTimeout(1000)
  if (term === retryTerm && !retried) {
    res.setHeader(
      'Set-Cookie',
      `${retryCookie}=1; Path=${listPath}; SameSite=Lax`
    )
    return sendJson(res, 503, { code: 'ACCEPTANCE_RETRY' })
  }
  if (!term && retried) {
    res.setHeader(
      'Set-Cookie',
      `${retryCookie}=; Path=${listPath}; SameSite=Lax; Max-Age=0`
    )
  }
  const filtered = records.filter((record) =>
    record.title.toLowerCase().includes(term)
  )
  return sendJson(res, 200, {
    assistant: { name, slug, list_is_public: true },
    total: filtered.length,
    next_offset: offset + limit < filtered.length ? offset + limit : null,
    results: filtered.slice(offset, offset + limit)
  })
}

const server = await preview({
  root,
  configFile: false,
  build: { outDir: values.dir },
  preview: { host: values.host, port: Number(values.port), strictPort: true },
  plugins: [
    {
      name: 'public-qa-acceptance-fixture',
      configurePreviewServer({ middlewares }) {
        middlewares.use(serveFixture)
      }
    }
  ]
})
server.printUrls()
console.log(`Acceptance route: /lens/assistants/${slug}/qa`)
console.log(`Empty list route: /lens/assistants/${emptySlug}/qa`)

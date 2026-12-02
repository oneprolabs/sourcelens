const pages = window.prototypePages
const checks = new Map(window.prototypeAcceptanceChecks)
const pageStatuses = window.prototypePageStatuses
const criteria = [
  '1440px 桌面原型对照',
  '390px 与 820px 布局对照',
  '浅色与深色主题',
  '一条主要操作链的实际结果',
  '一个失败或重试路径',
  '适用角色及中英西文'
]
const escapeHTML = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (character) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[
        character
      ]
  )
const statusLabel = (page) => pageStatuses[page.id] === '局部' ? '部分核验' : pageStatuses[page.id]
const isVerified = (check) => check.done === true
const countChecks = (page) => checks.get(page.id).filter(isVerified).length
const total = pages.length * criteria.length
const verified = pages.reduce((sum, page) => sum + countChecks(page), 0)
const pagesWithAllChecks = pages.filter((page) => countChecks(page) === criteria.length).length
const pagesPartiallyVerified = pages.filter((page) => pageStatuses[page.id] === '局部').length
const pagesPassed = pages.filter((page) => pageStatuses[page.id] === '验收通过').length
const percent = total
  ? Math.min(verified < total ? 99.9 : 100, Number(((verified / total) * 100).toFixed(1)))
  : 0
const setText = (selector, text) => (document.querySelector(selector).textContent = text)
setText('#checks-done', verified)
setText('#checks-total', total)
setText('#checks-percent', `${percent}%`)
setText('#hero-pages-total', `${pages.length} 个页面`)
setText('#pages-evidenced', `${pagesWithAllChecks} / ${pages.length}`)
setText('#pages-partial', `${pagesPartiallyVerified} / ${pages.length}`)
setText('#pages-passed', `${pagesPassed} / ${pages.length}`)
document.querySelector('#publist-signoff').hidden = pageStatuses.publist === '验收通过'
document.querySelector('#progress-fill').style.width = total ? `${(verified / total) * 100}%` : '0%'
const progressTrack = document.querySelector('.progress-track')
progressTrack.setAttribute('aria-valuemax', total)
progressTrack.setAttribute('aria-valuenow', verified)
progressTrack.setAttribute('aria-valuetext', `${verified} / ${total} 项已有核验证据，${percent}%`)

const rows = document.querySelector('#rows')
const search = document.querySelector('#search')
const sort = document.querySelector('#sort')
const expanded = new Set()
let filter = '全部'

function chapterRanges(evidence) {
  const references = evidence.matchAll(/§\s*\d+(?:\s*[–—-]\s*\d+)?(?:\s*[、，,]\s*§?\s*\d+(?:\s*[–—-]\s*\d+)?)*/g)
  return Array.from(references, ([reference]) =>
    reference.split(/[、，,]/).map((part) => {
      const [start, end = start] = part.match(/\d+/g).map(Number)
      return [start, end]
    })
  ).flat()
}

const searchIndex = new Map(pages.map((page) => [
  page.id,
  {
    text: [page.id, page.name, page.route, page.current, page.todo, page.group, pageStatuses[page.id], statusLabel(page)].join(' ').toLocaleLowerCase(),
    chapters: [page.evidence, ...checks.get(page.id).map((check) => check.evidence)].flatMap(chapterRanges)
  }
]))

function renderChecks(page) {
  return checks.get(page.id)
    .map((check, index) => {
      const done = isVerified(check)
      const { evidence } = check
      const explanation = evidence || '尚未整理到清单；请查验历史记录或补充核验。'
      return `<li><strong><span class="check-state ${done ? '' : 'pending'}">${done ? '已有证据' : '待整理'}</span>${escapeHTML(criteria[index])}</strong><small>${escapeHTML(explanation)}</small></li>`
    })
    .join('')
}

function render() {
  for (const detail of rows.querySelectorAll('details[data-page-id]')) {
    if (detail.open) expanded.add(detail.dataset.pageId)
    else expanded.delete(detail.dataset.pageId)
  }
  const query = search.value.trim().toLocaleLowerCase()
  const chapter = Number(query.match(/^§?\s*(\d+)$/)?.[1])
  const list = pages.filter((page) => {
    const allowed = filter === '全部' || page.group === filter || (filter === '优先关注' && page.priority)
    if (!allowed) return false
    const { text, chapters } = searchIndex.get(page.id)
    return text.includes(query) || chapters.some(([start, end]) => start <= chapter && chapter <= end)
  })
  if (sort.value === 'evidence') list.sort((a, b) => countChecks(b) - countChecks(a))
  if (sort.value === 'pending') list.sort((a, b) => countChecks(a) - countChecks(b))
  rows.innerHTML = list
    .map((page) => {
      const count = countChecks(page)
      const segments = checks.get(page.id)
        .map((check) => `<span class="${isVerified(check) ? 'done' : ''}"></span>`)
        .join('')
      return `<article class="page-card"><div class="card-top"><div><div class="page-title">${page.new ? '<span class="new">NEW</span>' : ''}<h3>${escapeHTML(page.name)}</h3><span class="group">${escapeHTML(page.group)}</span><span class="acceptance-status">整页：${escapeHTML(statusLabel(page))}</span></div><p class="page-route">${escapeHTML(page.route)}</p></div><div class="score"><strong>${count}</strong> / ${criteria.length}<small>项已有证据</small></div></div><div class="segments" aria-hidden="true">${segments}</div><div class="page-info"><p><b>当前进展：</b>${escapeHTML(page.current)}<span class="page-evidence">${escapeHTML(page.evidence)}</span></p><p><b>剩余验收项：</b>${escapeHTML(page.todo)}</p></div><details class="checks" data-page-id="${escapeHTML(page.id)}"${expanded.has(page.id) ? ' open' : ''}><summary>查看六项检查与证据</summary><ul class="check-list">${renderChecks(page)}</ul></details></article>`
    })
    .join('')
  document.querySelector('#empty').style.display = list.length ? 'none' : 'block'
  document.querySelector('#shown').textContent = `显示 ${list.length} / ${pages.length} 个页面`
}

document.querySelectorAll('.chip').forEach((button) =>
  button.addEventListener('click', () => {
    filter = button.dataset.filter
    document.querySelectorAll('.chip').forEach((item) =>
      item.setAttribute('aria-pressed', String(item === button))
    )
    render()
  })
)
search.addEventListener('input', render)
sort.addEventListener('change', render)
render()

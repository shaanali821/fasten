const input = document.querySelector("#searchForm input")
const statusLine = document.querySelector('#status')
const results = document.querySelector('#results')
let controller

const apiOrigin = location.hostname === 'shaanali821.github.io'
  ? 'https://fasten-search.onrender.com'
  : location.origin

async function api(path, fields, signal = new AbortController().signal) {
  const response = await fetch(apiOrigin + '/' + path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({contract: 'agent-search/1', ...fields}),
    signal: AbortSignal.any([signal, AbortSignal.timeout(70000)])
  })
  if (!response.ok) throw Error("Fasten unavailable")
  const data = await response.json()
  if (data.error) throw Error(data.error.message)
  return data
}

async function inspectResult(page, signal) {
  const {outline, warnings} = await api('inspect', {url:page.url, query:page.query}, signal)
  if (!outline.length) throw Error(warnings[0]?.detail || 'No readable passages.')
  const selected = outline.slice(0,3)
  for (const kind of ['table','chart']) {
    const entry = outline.find(item => item.kind === kind)
    if (entry && !selected.includes(entry)) selected.push(entry)
  }
  return Promise.all(selected.map(async item => {
    const result = await api('open', {url:page.url, slice_id:item.slice_id}, signal)
    return {heading:item.title, text:result.content, score:0, kind:item.kind,
      warnings:[...new Set([...warnings, ...result.warnings].map(w => w.detail))]}
  }))
}

async function wiki(params, signal) {
  const query = new URLSearchParams({action:'query', format:'json', formatversion:2, origin:'*', ...params})
  const response = await fetch('https://en.wikipedia.org/w/api.php?' + query, {signal})
  if (!response.ok) throw Error('Wikipedia unavailable')
  const data = await response.json()
  if (data.error) throw Error(data.error.info)
  return data.query?.pages || []
}

function words(text) {
  return new Set(text.toLowerCase().match(/[\p{L}\p{N}]+/gu) || [])
}

function matches(text, terms) {
  const tokens = words(text)
  return [...terms].filter(term => tokens.has(term)).length
}

async function wikiPassages(page, terms, signal) {
  const [full] = await wiki({titles:page.title, prop:'extracts', explaintext:1, exsectionformat:'wiki'}, signal)
  const sections = full.extract.split(/^== (.+?) ==$/m)
  const passages = []
  for (let i = 0; i < sections.length; i += 2) {
    const heading = sections[i-1] || 'Introduction'
    for (const text of sections[i].split('\n')) {
      if (text.length > 50) passages.push({heading, text, score:matches(text, terms) + matches(heading, terms)})
    }
  }
  return passages
}

function render(page, terms, signal) {
  const article = document.createElement('article')
  const title = document.createElement('h2')
  const summary = document.createElement('p')
  const source = document.createElement('a')
  const expand = document.createElement('button')
  title.textContent = page.title
  const intro = page.extract || 'Open the source to read this entry.'
  summary.textContent = intro
  source.href = page.url || 'https://en.wikipedia.org/?curid=' + page.pageid
  source.textContent = page.url ? new URL(page.url).hostname + ' →' : 'Wikipedia →'
  source.target = '_blank'
  source.rel = 'noopener'
  expand.textContent = 'Inspect passages'
  let details
  expand.onclick = async () => {
    if (details) {
      details.hidden = !details.hidden
      summary.hidden = !details.hidden
      expand.textContent = details.hidden ? 'Inspect passages' : 'Collapse'
      return
    }
    expand.disabled = true
    expand.textContent = 'Reading…'
    try {
      let passages
      try {
        passages = await inspectResult(page, signal)
      } catch (error) {
        if (signal.aborted) return
        if (new URL(page.url).hostname !== 'en.wikipedia.org' || error.message.includes('session')) throw error
        passages = await wikiPassages(page, terms, signal)
        statusLine.textContent = 'Showing passages directly from Wikipedia while Fasten is unavailable.'
      }
      if (!passages.length) throw Error('Empty page')
      details = document.createElement('div')
      const notices = new Set(passages.flatMap(p => p.warnings || []))
      for (const notice of notices) details.append(element('p', notice, 'notice'))
      for (const passage of passages.sort((a,b) => b.score - a.score).slice(0,5)) {
        const heading = document.createElement('h3')
        const paragraph = document.createElement('p')
        heading.textContent = (passage.kind ? passage.kind.toUpperCase() + ' · ' : '') + passage.heading
        if (passage.kind === 'table') paragraph.className = 'dataTable'
        paragraph.textContent = passage.text
        details.append(heading, paragraph, transfer("extract", passage.text, page), transfer("verify", passage.text, page))
      }
      summary.after(details)
      summary.hidden = true
      expand.textContent = 'Collapse'
    } catch (error) {
      if (!signal.aborted) statusLine.textContent = error.message
      expand.textContent = 'Retry passages'
    } finally {
      expand.disabled = false
    }
  }
  const toggle = element('button')
  toggle.dataset.source = page.url
  toggle.onclick = () => {
    if (selectedSources.has(page.url)) selectedSources.delete(page.url)
    else if (selectedSources.size < 4) selectedSources.set(page.url,page.title)
    updateSelection()
  }
  const meta = element('small', [page.date || 'Date unknown', page.trust != null
    ? 'Source score ' + Math.round(page.trust * 100) + '/100' : 'Wikipedia'].join(' · '))
  article.append(meta, title, summary, expand, toggle, source)
  results.append(article)
}

async function search(query) {
  if (!query) return
  controller?.abort()
  controller = new AbortController()
  const {signal} = controller
  input.value = query
  document.body.classList.add('active')
  results.replaceChildren()
  statusLine.textContent = 'Searching sources…'
  try {
    try {
      const data = await api('find', {query, role:role.value || null, freshness:age.value ? {max_age_days:Number(age.value)} : null}, signal)
      if (signal.aborted) return
      statusLine.textContent = data.results.length + ' results ranked by Fasten'
      data.results.forEach(item => render({...item, query, extract:item.why}, words(query), signal))
      syncToggles()
      if (!data.results.length) statusLine.textContent = 'No matches. Try a shorter query or another date range.'
      return
    } catch (error) {
      if (signal.aborted) return
      statusLine.textContent = 'Fasten unavailable. Searching Wikipedia directly…'
    }
    const pages = await wiki({generator:'search', gsrsearch:query, gsrlimit:10, prop:'extracts|info',
      exintro:1, explaintext:1, exchars:280, exlimit:10}, signal)
    if (signal.aborted) return
    const terms = words(query + " " + role.value)
    const score = page => 2 * matches(page.title, terms) + matches(page.extract || '', terms) + 1 / page.index
    pages.sort((a,b) => score(b) - score(a))
    statusLine.textContent = pages.length ? pages.length + ' results from Wikipedia directly' : 'No results. Try a shorter topic.'
    if (age.value) statusLine.textContent += ' · Publication dates unknown'
    pages.forEach(page => {
      const url = 'https://en.wikipedia.org/wiki/' + encodeURIComponent(page.title.replaceAll(' ', '_'))
      render({...page, url, query}, terms, signal)
    })
    syncToggles()
  } catch {
    if (!signal.aborted) statusLine.textContent = 'Could not reach Wikipedia. Please search again.'
  }
}

document.querySelector("#searchForm").onsubmit = event => {
  event.preventDefault()
  search(input.value.trim())
}
document.querySelectorAll('#examples button').forEach(button => {
  button.onclick = () => search(button.textContent)
})

const byId = id => document.getElementById(id)
const role = byId('role')
const age = byId('age')
const run = byId('run')
const runtime = byId('runtime')
byId('docs').href = apiOrigin + '/docs'

function element(tag, value, className) {
  const node = document.createElement(tag)
  if (value != null) node.textContent = value
  if (className) node.className = className
  return node
}

function transfer(tool, text, page) {
  const button = element('button', tool === 'extract' ? 'Extract snippet' : 'Verify citation')
  button.onclick = () => {
    const form = byId(tool + 'Form')
    form.reset()
    form.elements.text.value = text
    if (tool === 'extract') form.elements.query.value = page.query
    else {
      form.elements.claim.value = ''
      clearSource()
      byId('sourceAddress').value = page.url
      byId('sourceStatus').textContent = 'Search passage selected. Load the full source to check its links.'
      form.dispatchEvent(new Event('input'))
    }
    byId(tool === 'extract' ? 'snippet' : 'verdict').replaceChildren()
    location.hash = tool
    form.querySelector('input').focus()
  }
  return button
}

function metric(title, number) {
  const box = element('div', null, 'metric')
  const track = element('div', null, 'track')
  const bar = element('div')
  bar.style.width = number + '%'
  track.append(bar)
  box.append(element('strong', number + '%'), element('p',title), track)
  return box
}

function suite(title, rows, headers, values, caption) {
  const box = element('div', null, 'suite')
  const head = element('div', null, 'suitehead')
  const passed = rows.filter(row => row.passed).length
  head.append(element('h2', title + '  ·  ' + passed + '/' + rows.length), element('span', caption))
  const scroll = element('div', null, 'scroll')
  const table = element('table')
  const labels = table.createTHead().insertRow()
  for (const label of [...headers, 'Result', 'ms']) labels.append(element('th', label))
  const body = table.createTBody()
  for (const item of rows) {
    const row = body.insertRow()
    const info = element('details')
    info.append(element('summary', item.query || item.claim))
    info.append(element('p', item.quote || item.evidence || 'No matching passage'))
    if (item.linked_evidence) info.append(element('p', 'Linked source · ' + item.linked_evidence))
    if (item.quote_exact === false) info.append(element('p', 'Submitted quotation differs from source.'))
    row.insertCell().append(info)
    for (const value of values(item)) {
      const cell = row.insertCell()
      cell.textContent = value
      if (value.endsWith('%')) cell.className = 'saved'
    }
    row.insertCell().append(element('span', item.passed ? 'PASS' : 'FAIL', item.passed ? 'pass' : 'fail'))
    row.insertCell().textContent = item.ms.toFixed(2)
  }
  scroll.append(table)
  box.append(head, scroll)
  return box
}

const selectedSources = new Map()
const comparison = byId('comparison')
const comparisonResult = byId('comparisonResult')
let comparisonRequest

function syncToggles() {
  for (const button of results.querySelectorAll('button[data-source]')) {
    const selected = selectedSources.has(button.dataset.source)
    button.textContent = selected ? 'Remove from comparison' : 'Add to comparison'
    button.setAttribute('aria-pressed', String(selected))
    button.disabled = !selected && selectedSources.size >= 4
  }
}

function updateSelection() {
  comparisonRequest?.abort()
  const count = selectedSources.size
  byId('sourceCount').textContent = count
  byId('compareButton').disabled = count < 2
  byId('clearSources').disabled = !count
  const list = byId('sourceList')
  list.replaceChildren()
  comparisonResult.replaceChildren()
  for (const [url, title] of selectedSources) {
    const row = element('div', null, 'selection')
    const link = element('a', title)
    link.href = url
    link.target = '_blank'
    link.rel = 'noopener'
    const remove = element('button','Remove')
    remove.onclick = () => {
      selectedSources.delete(url)
      updateSelection()
    }
    row.append(link, remove)
    list.append(row)
  }
  if (count < 2) list.append(element('p', count ? 'Add at least one more source.' : 'Add sources from the Search tab.'))
  syncToggles()
}

byId('clearSources').onclick = () => {
  selectedSources.clear()
  updateSelection()
}
comparison.onsubmit = async event => {
  event.preventDefault()
  comparisonRequest?.abort()
  const request = new AbortController()
  comparisonRequest = request
  const query = comparison.querySelector('input').value.trim()
  if (!query || selectedSources.size < 2) return
  byId('compareButton').disabled = true
  comparisonResult.textContent = 'Reading selected documents…'
  try {
    const data = await api('research', {query, urls:[...selectedSources.keys()]}, request.signal)
    if (request.signal.aborted) return
    comparisonResult.replaceChildren()
    const ids = data.evidence.map(item => item.url)
    for (const pair of data.connections) {
      const names = pair.sources.map(url => '[' + (ids.indexOf(url) + 1) + ']').join(' and ')
      comparisonResult.append(element('p', names + ' share ' + pair.shared.join(', ')))
    }
    for (const [index,item] of data.evidence.entries()) {
      const card = element('article')
      const link = element('a', '[' + (index+1) + '] ' + selectedSources.get(item.url) + ' →')
      link.href = item.url
      link.target = '_blank'
      link.rel = 'noopener'
      card.append(link)
      if (item.quote) {
        card.append(element('h3', item.title), element('blockquote', item.quote),
                    element('small', item.output_tokens + ' tokens · ' + item.ms + ' ms'),
                    transfer('verify',item.quote,{url:item.url,query}))
      } else card.append(element('p',item.error))
      comparisonResult.append(card)
    }
  } catch (error) {
    if (!request.signal.aborted) comparisonResult.textContent = error.message
  } finally {
    if (!request.signal.aborted) byId('compareButton').disabled = false
  }
}
updateSelection()

let started = false
async function benchmark() {
  started = true
  run.disabled = true
  runtime.textContent = 'Running 25 checks on Fasten…'
  byId('metrics').replaceChildren()
  byId('suites').replaceChildren()
  try {
    const data = await api('benchmark', {})
    const count = n => n.toLocaleString('en-US')
    byId('metrics').append(metric('Average token savings', data.reduction),
      metric('Exact answer hit rate', data.hits), metric('Verdict accuracy', data.accuracy),
      metric('Quote fidelity', data.fidelity))
    byId('suites').append(
      suite('Snippet extraction', data.lookups, ['Question','Expected','Input → output','Saved'],
        r => [r.expected, count(r.input_tokens) + ' → ' + r.output_tokens, r.saved + '%'],
        'API reference · ' + count(data.reference_tokens) + ' tokens'),
      suite('Citation verification', data.checks, ['Claim','Expected','Verdict','Quote check'],
        r => [r.expected,r.verdict,r.faithful ? 'Passed' : 'Failed'], 'Includes one-hop checks'))
    runtime.textContent = 'Completed ' + new Date().toLocaleTimeString() + ' · ' + data.ms + ' ms'
  } catch {
    runtime.textContent = 'Benchmark unavailable. Run again to retry.'
  } finally {
    run.disabled = false
  }
}
run.onclick = benchmark

function navigate() {
  const id = [...document.querySelectorAll('main section')].some(s => s.id === location.hash.slice(1))
    ? location.hash.slice(1) : 'combined'
  document.querySelectorAll('main section').forEach(s => s.hidden = s.id !== id)
  for (const a of document.querySelectorAll('nav a')) {
    if (a.hash === '#' + id) {
      a.setAttribute('aria-current', 'page')
      a.parentElement.scrollLeft = a.offsetLeft - 80
    } else a.removeAttribute('aria-current')
  }
  if (id === 'benchmark' && !started) benchmark()
  window.scrollTo(0,0)
}
window.addEventListener('hashchange', navigate)
navigate()

async function checkHealth() {
  const health = byId('health')
  try {
    const response = await fetch(apiOrigin + '/health', {signal:AbortSignal.timeout(65000)})
    if ((await response.json()).contract !== 'agent-search/1') throw Error()
    health.textContent = 'API online'
    health.className = 'online'
  } catch {
    health.textContent = 'API unavailable'
    health.className = ''
  }
}
checkHealth()
setInterval(checkHealth, 120000)

function toolForm(name, outputId, display) {
  const form = byId(name + 'Form')
  const output = byId(outputId)
  let current
  form.oninput = () => {
    current?.abort()
    output.replaceChildren()
  }
  form.onsubmit = async event => {
    event.preventDefault()
    current?.abort()
    current = new AbortController()
    const signal = current.signal
    const fields = Object.fromEntries(new FormData(form))
    output.textContent = 'Reading evidence…'
    try {
      const data = await api(name, fields, signal)
      if (signal.aborted) return
      const panel = element('div', null, 'panel')
      display(panel, data)
      output.replaceChildren(panel)
      output.scrollIntoView({block:'nearest'})
    } catch (error) {
      if (!signal.aborted) output.textContent = error.message
    }
  }
}
toolForm('extract', 'snippet', (panel, data) => {
  panel.append(element('h2', data.quote ? 'Source excerpt' : 'No matching passage'))
  if (data.quote) panel.append(element('p', data.quote),
    element('small', data.input_tokens + ' → ' + data.output_tokens + ' tokens · ' + data.saved + '% saved · character ' + (data.offset + 1)))
})
const citation = byId('verifyForm')
const fields = citation.elements
const address = byId('sourceAddress')
let loading

function clearSource() {
  loading?.abort()
  fields.source_url.value = ''
  fields.linked_url.replaceChildren(new Option('Skip or paste a reference below', ''))
  byId('linkPicker').hidden = true
  byId('manualLink').hidden = false
  fields.linked_text.disabled = false
  byId('sourceStatus').textContent = ''
  byId('loadSource').disabled = false
}
address.oninput = clearSource
fields.text.oninput = clearSource
fields.linked_url.onchange = () => {
  fields.linked_text.disabled = Boolean(fields.linked_url.value)
  byId('manualLink').hidden = fields.linked_text.disabled
}
byId('loadSource').onclick = async () => {
  if (!address.value || !address.reportValidity()) {
    address.focus()
    byId('sourceStatus').textContent = 'Enter a source URL first.'
    return
  }
  clearSource()
  citation.dispatchEvent(new Event('input'))
  const signal = (loading = new AbortController()).signal
  byId('loadSource').disabled = true
  const status = byId('sourceStatus')
  status.textContent = 'Reading source…'
  try {
    const page = await api('citation-source', {url:address.value}, signal)
    if (signal.aborted) return
    fields.text.value = page.text
    fields.source_url.value = address.value
    fields.linked_text.value = ''
    fields.quote.value = ''
    for (const link of page.links) {
      fields.linked_url.add(new Option(link.label + ' — ' + link.url, link.url))
    }
    byId('linkPicker').hidden = !page.links.length
    status.textContent = page.title + ' · ' + page.links.length + ' available links. Quotes use extracted text.'
  } catch (error) {
    if (!signal.aborted) status.textContent = error.message
  } finally {
    if (!signal.aborted) byId('loadSource').disabled = false
  }
}
byId('exampleAudit').onclick = () => {
  citation.reset()
  clearSource()
  fields.claim.value = 'Access tokens expire after 15 minutes.'
  fields.text.value = 'Security guide. Access tokens expire after 15 minutes.'
  fields.quote.value = fields.claim.value
  fields.linked_text.value = 'Access tokens expire after 30 minutes.'
  citation.requestSubmit()
}

function proof(panel, title, decision, text, offset, url, conflicts) {
  panel.append(element('h3', title + ' · ' + decision))
  if (url) {
    const link = element('a', url)
    link.href = url
    link.target = '_blank'
    link.rel = 'noopener'
    panel.append(link)
  }
  if (text) {
    panel.append(element('blockquote', text), element('small', 'Character ' + (offset + 1)))
  }
  for (const sentence of conflicts) panel.append(element('blockquote', sentence))
}
toolForm('verify', 'verdict', (panel, data) => {
  panel.append(element('h2', data.verdict === 'insufficient' ? 'Insufficient evidence' : data.verdict.toUpperCase()))
  panel.append(element('p', data.reason))
  if (data.quote_exact !== null) panel.append(element('small', data.quote_exact
    ? 'Exact quotation at character ' + (data.quote_offset + 1) : 'Quotation missing or changed'))
  proof(panel, 'Primary source', data.primary_verdict, data.evidence, data.evidence_offset, data.source_url, data.conflicts)
  if (data.linked_verdict) proof(panel, data.hop_verified ? 'Verified source link' : 'Pasted reference',
    data.linked_verdict, data.linked_evidence, data.linked_offset, data.linked_url, data.linked_conflicts)
  const download = element('button', 'Download audit JSON')
  download.type = 'button'
  const report = JSON.stringify({claim:fields.claim.value, quotation:fields.quote.value, ...data}, null, 2)
  download.onclick = () => {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([report], {type:'application/json'}))
    a.download = 'fasten-citation.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
  panel.append(element('hr'), download)
})

function resetSearch() {
  controller?.abort()
  document.body.classList.remove('active')
  byId('searchForm').reset()
  results.replaceChildren()
  statusLine.textContent = ''
  window.scrollTo(0, 0)
}
document.querySelector('.brand').onclick = resetSearch
input.addEventListener('input', () => {
  if (!input.value) resetSearch()
})
for (const filter of [role, age]) {
  filter.onchange = () => {
    if (input.value.trim()) search(input.value.trim())
  }
}

function drawWaves() {
  const canvas = byId('waves')
  const width = canvas.clientWidth
  const height = canvas.clientHeight
  if (!width || !height) return
  const scale = Math.min(2, devicePixelRatio)
  canvas.width = width * scale
  canvas.height = height * scale
  const ctx = canvas.getContext('2d')
  ctx.scale(scale, scale)
  for (const side of [0, 1]) {
    ctx.save()
    ctx.translate(side * width, 0)
    ctx.scale(side ? -1 : 1, 1)
    const reach = width * 0.36
    const fade = ctx.createLinearGradient(0,0,reach,0)
    fade.addColorStop(0,'#ff7028bb')
    fade.addColorStop(0.6,'#ff6e245c')
    fade.addColorStop(1,'#ff862100')
    ctx.strokeStyle = fade
    ctx.lineWidth = 0.8
    for (let i = 0; i < 43; i++) {
      const offset = (i / 42 - 0.5) * height
      ctx.beginPath()
      ctx.moveTo(0, height * 0.48 + offset * 0.66)
      ctx.bezierCurveTo(reach * 0.36, height * 0.02 + offset,
        reach * 0.42, height * 0.96 - offset, reach, height * 0.54 + offset * 0.65)
      ctx.stroke()
    }
    ctx.restore()
  }
}
new ResizeObserver(drawWaves).observe(byId('waves'))

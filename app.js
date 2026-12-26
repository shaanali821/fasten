const canvas = document.querySelector('canvas').getContext('2d')
canvas.scale(3, 3)
canvas.translate(95, 117)
for (let i = -5; i <= 5; i++) {
  canvas.save()
  canvas.rotate(i * 0.133)
  canvas.fillStyle = i === 5 ? '#ff542b' : '#fffdf6'
  canvas.strokeStyle = '#292925'
  canvas.lineWidth = 1.3
  canvas.beginPath()
  canvas.roundRect(-26, -100, 52, 98, 4)
  canvas.fill()
  canvas.stroke()
  canvas.fillStyle = '#292925'
  for (let line = 0; line < 7; line++) {
    canvas.fillRect(-17, -89 + line * 6, line % 3 ? 34 : 22, 1.4)
  }
  canvas.restore()
}

const input = document.querySelector('input')
const statusLine = document.querySelector('#status')
const results = document.querySelector('#results')
let controller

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

function render(page, terms, signal) {
  const article = document.createElement('article')
  const title = document.createElement('h2')
  const summary = document.createElement('p')
  const source = document.createElement('a')
  const expand = document.createElement('button')
  title.textContent = page.title
  const intro = page.extract || 'Open the source to read this entry.'
  summary.textContent = intro
  source.href = 'https://en.wikipedia.org/?curid=' + page.pageid
  source.textContent = 'Wikipedia ↗'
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
      const [full] = await wiki({pageids:page.pageid, prop:'extracts', explaintext:1, exsectionformat:'wiki'}, signal)
      const sections = full.extract.split(/^== (.+?) ==$/m)
      const passages = []
      for (let i = 0; i < sections.length; i += 2) {
        const heading = sections[i-1] || 'Introduction'
        for (const text of sections[i].split('\n')) {
          if (text.length > 50) passages.push({heading, text, score:matches(text, terms) + matches(heading, terms)})
        }
      }
      if (!passages.length) throw Error('Empty page')
      details = document.createElement('div')
      for (const passage of passages.sort((a,b) => b.score - a.score).slice(0,3)) {
        const heading = document.createElement('h3')
        const paragraph = document.createElement('p')
        heading.textContent = passage.heading
        paragraph.textContent = passage.text
        details.append(heading, paragraph)
      }
      summary.after(details)
      summary.hidden = true
      expand.textContent = 'Collapse'
    } catch {
      expand.textContent = 'Retry passages'
    } finally {
      expand.disabled = false
    }
  }
  article.append(title, summary, expand, source)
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
  statusLine.textContent = 'Searching Wikipedia…'
  try {
    const pages = await wiki({generator:'search', gsrsearch:query, gsrlimit:10, prop:'extracts',
      exintro:1, explaintext:1, exchars:280, exlimit:10}, signal)
    if (signal.aborted) return
    const terms = words(query)
    const score = page => 2 * matches(page.title, terms) + matches(page.extract || '', terms) + 1 / page.index
    pages.sort((a,b) => score(b) - score(a))
    statusLine.textContent = pages.length ? pages.length + ' ranked results' : 'No results. Try a shorter topic.'
    pages.forEach(page => render(page, terms, signal))
  } catch {
    if (!signal.aborted) statusLine.textContent = 'Could not reach Wikipedia. Please search again.'
  }
}

document.querySelector('form').onsubmit = event => {
  event.preventDefault()
  search(input.value.trim())
}
document.querySelectorAll('#examples button').forEach(button => {
  button.onclick = () => search(button.textContent)
})

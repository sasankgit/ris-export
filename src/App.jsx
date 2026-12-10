import { useRef, useState } from 'react'
import { strFromU8, unzipSync } from 'fflate'
import { version } from '../package.json'
import './App.css'

const FORMATS = '.ris,.bib,.bibtex,.nbib,.csv,.tsv,.txt'
const EXTENSIONS = new Set(FORMATS.split(','))
const MAX_FILES = 32
const MAX_BYTES = 95 * 1024 * 1024
const SUPPORT = 'https://support.covidence.org/help/study-imports'
const number = new Intl.NumberFormat()
const local = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
const serverUnavailable = local
  ? 'The processing server is unreachable. From the app folder, run npm run dev or npm start and open the URL it prints.'
  : 'This deployment could not reach the processing server. Check /api/health on this domain.'

function size(bytes) {
  if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MiB'
  if (bytes >= 1024) return (bytes / 1024).toFixed(1) + ' KiB'
  return bytes + ' B'
}

async function unpackBundle(response) {
  const archive = await response.blob()
  const entries = unzipSync(new Uint8Array(await archive.arrayBuffer()), {
    filter: ({ name }) => name === 'batch_summary.json' || /^covidence_import\/[^/]+\.ris$/.test(name),
  })
  if (!entries['batch_summary.json']) throw new Error('The server returned a ZIP without batch results.')
  const result = JSON.parse(strFromU8(entries['batch_summary.json']))
  const files = result.files.map((file) => {
    const bytes = entries['covidence_import/' + file.name]
    if (!bytes) throw new Error('The server returned a ZIP with a missing RIS file.')
    return [file.name, bytes]
  })
  return {
    ...result,
    zipUrl: URL.createObjectURL(archive),
    fileUrls: Object.fromEntries(files.map(([name, bytes]) => [
      name, URL.createObjectURL(new Blob([bytes], { type: 'application/x-research-info-systems' })),
    ])),
  }
}

function inferSource(name) {
  if (/scopus/i.test(name)) return 'Scopus'
  if (/wos|web.of.science|^savedrecs/i.test(name)) return 'Web of Science'
  if (/\.nbib$|pubmed/i.test(name)) return 'PubMed'
  if (/\beric\b|^eric/i.test(name)) return 'ERIC'
  if (/^acm/i.test(name)) return 'ACM Digital Library'
  if (/ieee/i.test(name)) return 'IEEE Xplore'
  if (/psycinfo/i.test(name)) return 'PsycINFO'
  if (/openalex/i.test(name)) return 'OpenAlex'
  return ''
}

function Glyph({ name }) {
  return <span aria-hidden="true" className={'glyph glyph-' + name} />
}

function FileRow({ item, first, last, busy, onChange, onRemove, onMove }) {
  return (
    <li className="file-row">
      <div className="file-top">
        <span className="file-mark"><Glyph name="file" /></span>
        <div className="file-name">
          <strong title={item.file.name}>{item.file.name}</strong>
          <span>{size(item.file.size)}</span>
        </div>
        <div className="file-actions">
          <button type="button" title="Move earlier" aria-label={'Move ' + item.file.name + ' earlier'} disabled={first || busy} onClick={() => onMove(-1)}>↑</button>
          <button type="button" title="Move later" aria-label={'Move ' + item.file.name + ' later'} disabled={last || busy} onClick={() => onMove(1)}>↓</button>
          <button type="button" title="Remove file" aria-label={'Remove ' + item.file.name} disabled={busy} onClick={onRemove}>×</button>
        </div>
      </div>
      <label className="field">
        <span>Source database</span>
        <input required value={item.database} maxLength={80} list="database-options" placeholder="e.g. Scopus" onChange={(e) => onChange('database', e.target.value)} />
      </label>
      <details className="file-details">
        <summary>Search details <span>optional</span></summary>
        <div className="detail-fields">
          <label className="field query"><span>Search query</span>
            <textarea rows={2} value={item.query} maxLength={32768} onChange={(e) => onChange('query', e.target.value)} />
          </label>
          <label className="field"><span>Search date</span>
            <input type="date" value={item.searchDate} onChange={(e) => onChange('searchDate', e.target.value)} />
          </label>
          <label className="field"><span>Reported hits for this export</span>
            <input type="number" min="0" max={Number.MAX_SAFE_INTEGER} step="1" value={item.reportedHits} onChange={(e) => onChange('reportedHits', e.target.value)} />
          </label>
        </div>
      </details>
    </li>
  )
}

function BatchResult({ result, onClear }) {
  const { counts, files, id, inputs, missing } = result
  const url = '/api/batches/' + id + '/'
  const warnings = inputs.filter((input) => input.warning)
  return (
    <section className="panel results" aria-labelledby="results-heading">
      <div className="panel-head results-head">
        <div>
          <div className="status-label"><span />{result.sample ? 'Synthetic sample' : 'Batch ready'}</div>
          <h2 id="results-heading" tabIndex={-1}>Your import files</h2>
        </div>
        <button type="button" className="text-button" onClick={onClear}>Clear results</button>
      </div>
      <dl className="metrics">
        <div><dt>References read</dt><dd>{number.format(counts.records_read)}</dd></div>
        <div><dt>Duplicates removed</dt><dd>{number.format(counts.duplicates_removed)}</dd></div>
        <div><dt>Unique references</dt><dd>{number.format(counts.unique_contributed)}</dd></div>
      </dl>
      {warnings.length > 0 && <ul className="warnings">{warnings.map((row, i) =>
        <li key={i}><strong>{row.input_file}</strong> listed {number.format(row.reported_hits)} hits but contained {number.format(row.records_read)} references.</li>
      )}</ul>}
      {(missing.abstracts > 0 || missing.dois > 0) && (
        <p className="record-note">Some source records lack metadata. Missing abstracts: {number.format(missing.abstracts)}. Missing DOIs: {number.format(missing.dois)}.</p>
      )}
      <div className="download-head">
        <div><h3>RIS files</h3><p>Upload each file separately in Covidence.</p></div>
        <a className="button secondary" href={result.zipUrl || url + 'covidence-import.zip'} download="covidence-import.zip"><Glyph name="download" /> Download ZIP</a>
      </div>
      <ul className="downloads">
        {files.map((file) => <li key={file.name}>
          <span className="file-mark"><Glyph name="file" /></span>
          <div className="file-name"><strong>{file.name}</strong><span>{file.source} · {number.format(file.records)} references · {size(file.bytes)}</span></div>
          <a className="button small-button" aria-label={'Download ' + file.name} href={result.fileUrls?.[file.name] || url + encodeURIComponent(file.name)} download={file.name}>Download RIS <span aria-hidden="true">↓</span></a>
        </li>)}
      </ul>
      <details className="source-summary">
        <summary>Counts by source</summary>
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col">Source</th><th scope="col">Read</th><th scope="col">Duplicates removed</th><th scope="col">Kept</th></tr></thead>
            <tbody>{Object.entries(counts.sources).map(([source, values]) => (
              <tr key={source}><th scope="row">{source}</th><td>{number.format(values.records_read)}</td><td>{number.format(values.duplicates_removed)}</td><td>{number.format(values.unique_contributed)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </details>
      <p className="record-note">The ZIP includes all RIS files, the search and deduplication logs, and PRISMA counts. {result.zipUrl ? 'Download your files before closing or reloading this page.' : 'Downloads expire after 30 minutes.'}</p>
    </section>
  )
}

function App() {
  const [items, setItems] = useState([])
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const picker = useRef(null)
  const dragDepth = useRef(0)

  function addFiles(files) {
    if (!files.length || busy) return
    const invalid = files.find((file) => !EXTENSIONS.has(file.name.slice(file.name.lastIndexOf('.')).toLowerCase()) || file.size === 0)
    if (invalid) {
      setError('Choose a nonempty database export. Check the file format for ' + invalid.name + '.')
      return
    }
    const existing = new Set(items.map((item) => JSON.stringify([item.file.name, item.file.size, item.file.lastModified])))
    const added = files.filter((file) => {
      const key = JSON.stringify([file.name, file.size, file.lastModified])
      if (existing.has(key)) return false
      existing.add(key)
      return true
    })
    const totalSize = [...items.map((item) => item.file), ...added].reduce((sum, f) => sum + f.size, 0)
    if (items.length + added.length > MAX_FILES || totalSize > MAX_BYTES) {
      setError('Choose up to 32 files with a combined size of 95 MiB or less.')
      return
    }
    setItems([...items, ...added.map((file) => ({
      id: crypto.randomUUID(), file, database: inferSource(file.name), query: '', searchDate: '', reportedHits: '',
    }))])
    setError('')
  }

  function updateFile(id, name, value) {
    setItems((current) => current.map((item) => item.id === id ? { ...item, [name]: value } : item))
  }

  function moveFile(index, offset) {
    setItems((current) => {
      const next = [...current]
      const [item] = next.splice(index, 1)
      next.splice(index + offset, 0, item)
      return next
    })
  }

  function discardResult(batch) {
    if (batch.zipUrl) {
      for (const url of [batch.zipUrl, ...Object.values(batch.fileUrls)]) URL.revokeObjectURL(url)
    } else {
      // Failed cleanup is recovered by batch expiry on the local server.
      void fetch('/api/batches/' + batch.id, { method: 'DELETE' }).catch(() => {})
    }
  }

  async function build(sample) {
    if (busy) return
    if (!sample && items.some((item) => !item.database.trim())) {
      setError('Enter a source database for each file.')
      return
    }
    setBusy(true)
    setError('')
    try {
      let data
      if (!sample) {
        data = new FormData()
        for (const item of items) data.append('files', item.file)
        data.append('metadata', JSON.stringify(items.map(({ database, query, searchDate, reportedHits }) => ({
          database, query, searchDate, reportedHits: reportedHits === '' ? null : Number(reportedHits),
        }))))
      }
      const response = await fetch(sample ? '/api/batches?sample=1' : '/api/batches', { method: 'POST', body: data })
      let payload
      if (response.ok && response.headers.get('content-type')?.includes('application/zip')) {
        payload = await unpackBundle(response)
      } else {
        try {
          payload = await response.json()
        } catch {
          if (response.status === 413) throw new Error('The hosting service rejected this upload as too large.')
          const reply = response.headers.get('content-type')?.includes('text/html') ? 'a web page' : 'an unexpected response'
          throw new Error(serverUnavailable + ' The upload endpoint returned ' + reply + ' (HTTP ' + response.status + ').')
        }
      }
      if (!response.ok) throw new Error(payload.error || 'The batch could not be created.')
      if (result) discardResult(result)
      setResult(payload)
      requestAnimationFrame(() => {
        const heading = document.getElementById('results-heading')
        heading?.focus({ preventScroll: true })
        heading?.scrollIntoView({ block: 'nearest' })
      })
    } catch (err) {
      setError(err instanceof TypeError ? serverUnavailable : err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <header className="topbar">
        <div className="shell nav">
          <div className="nav-brand">
            <a href="/" className="wordmark"><span className="brand-icon"><Glyph name="stack" /></span> Reference Intake</a>
            <span className="app-version" aria-label={'App version ' + version}>v{version}</span>
          </div>
          <a className="guide-link" href={SUPPORT} target="_blank" rel="noreferrer">Covidence import guide <span aria-hidden="true">↗</span></a>
        </div>
      </header>
      <main className="shell">
        <section className="intro">
          <div className="intro-inner">
            <h1>Prepare references<br className="desktop-break" /> for Covidence.</h1>
            <p>Combine database exports, remove duplicates, and download RIS files ready for import.</p>
          </div>
          <div className="hero-art" aria-hidden="true"><i /><i /><i /></div>
        </section>
        <div className="workspace">
          <div className="main-column">
            <form className="panel intake" onSubmit={(event) => { event.preventDefault(); void build(false) }}>
              <div className="panel-head">
                <h2>Database exports</h2>
                <p>Add your files and confirm where they came from.</p>
              </div>
              <div
                className={'dropzone' + (dragging ? ' dragging' : '')}
                onDragEnter={(event) => { event.preventDefault(); dragDepth.current += 1; if (!busy) setDragging(true) }}
                onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = busy ? 'none' : 'copy' }}
                onDragLeave={(event) => { event.preventDefault(); dragDepth.current -= 1; if (dragDepth.current <= 0) setDragging(false) }}
                onDrop={(event) => {
                  event.preventDefault()
                  dragDepth.current = 0
                  setDragging(false)
                  addFiles(Array.from(event.dataTransfer.files))
                }}
              >
                <span className="upload-icon"><Glyph name="upload" /></span>
                <strong>Drop your export files here</strong>
                <span className="formats">RIS, BibTeX, PubMed NBIB, CSV, TSV or TXT</span>
                <button type="button" className="button secondary choose" disabled={busy} onClick={() => picker.current.click()}>{items.length ? 'Add files' : 'Choose files'}</button>
                <input ref={picker} type="file" multiple accept={FORMATS} hidden disabled={busy} onChange={(event) => {
                  addFiles(Array.from(event.target.files))
                  event.target.value = ''
                }} />
              </div>

              <fieldset disabled={busy} className="file-fields">
                <datalist id="database-options">
                  {['Scopus', 'Web of Science', 'ERIC', 'PubMed', 'ACM Digital Library', 'IEEE Xplore', 'PsycINFO', 'OpenAlex'].map((db) => <option key={db} value={db} />)}
                </datalist>
                {items.length > 0 && <ul className="file-list" aria-label="Selected exports">
                  {items.map((item, index) => <FileRow key={item.id} item={item} first={index === 0} last={index === items.length - 1} busy={busy}
                    onChange={(field, value) => updateFile(item.id, field, value)}
                    onRemove={() => { setItems((current) => current.filter((entry) => entry.id !== item.id)); setError('') }}
                    onMove={(offset) => moveFile(index, offset)} />)}
                </ul>}
              </fieldset>
              {items.length > 1 && <p className="record-note priority">File order sets source attribution when a reference occurs in several exports.</p>}
              {error && <p role="alert" className="error">{error}</p>}
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={busy || !items.length}>{busy ? 'Preparing files…' : 'Prepare import files'} <span aria-hidden="true">→</span></button>
                <button type="button" className="text-button" disabled={busy} onClick={() => void build(true)}>Try a sample batch</button>
              </div>
              <span className="screen-reader" role="status">{busy ? 'Merging exports and preparing downloads.' : ''}</span>
            </form>
            {result && <BatchResult result={result} onClear={() => { discardResult(result); setResult(null) }} />}
          </div>
          <aside className="sidebar">
            <h2>Import workflow</h2>
            <ol>
              <li><span>01</span><div><strong>Export from each database</strong><p>Include full citation records and abstracts where available.</p></div></li>
              <li><span>02</span><div><strong>Prepare your batch</strong><p>The tool merges duplicates and splits RIS files by source.</p></div></li>
              <li><span>03</span><div><strong>Import into Covidence</strong><p>Open your review’s Import page and choose one RIS file at a time.</p></div></li>
            </ol>
            <div className="sidebar-note">
              <Glyph name="download" />
              <p><strong>Keep the ZIP for your records.</strong> It contains the RIS files and audit logs. Unzip it before selecting an RIS file in Covidence.</p>
            </div>
          </aside>
        </div>
        <footer className="footer"><span>Reference Intake</span><span>{local ? 'Files are processed on this computer.' : 'Files are processed by this app’s hosting service.'}</span></footer>
      </main>
    </>
  )
}

export default App

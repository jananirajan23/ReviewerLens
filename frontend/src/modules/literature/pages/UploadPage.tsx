/**
 * UploadPage — Agent 1 PDF upload experience.
 *
 * Accepts a student project PDF and optional override fields.
 * Calls the backend analyze-pdf endpoint and navigates to the result page.
 */
import { useState, useRef, type FormEvent, type DragEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { analyzePdf, type ApiError } from '../services/agent1Api'
import type { PdfAnalysisResponse } from '../types'
import styles from './UploadPage.module.css'

export function UploadPage({
  onResult,
}: {
  onResult: (r: PdfAnalysisResponse) => void
}) {
  const navigate = useNavigate()

  // ── state ────────────────────────────────────────────────────────────────
  const [file, setFile]                 = useState<File | null>(null)
  const [dragging, setDragging]         = useState(false)
  const [analysing, setAnalysing]       = useState(false)
  const [error, setError]               = useState<string | null>(null)
  const [showOptional, setShowOptional] = useState(false)

  // optional override fields
  const [title, setTitle]               = useState('')
  const [problem, setProblem]           = useState('')
  const [objectives, setObjectives]     = useState('')
  const [approach, setApproach]         = useState('')
  const [gap, setGap]                   = useState('')

  const fileInput = useRef<HTMLInputElement>(null)

  // ── file handling ─────────────────────────────────────────────────────────
  function handleFileChange(f: File | null) {
    if (!f) return
    if (!f.name.toLowerCase().endsWith('.pdf')) {
      setError('Only PDF files are accepted.')
      setFile(null)
      return
    }
    setError(null)
    setFile(f)
  }

  function onInputChange(e: React.ChangeEvent<HTMLInputElement>) {
    handleFileChange(e.target.files?.[0] ?? null)
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    handleFileChange(e.dataTransfer.files?.[0] ?? null)
  }

  // ── submit ────────────────────────────────────────────────────────────────
  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!file) { setError('Please select a PDF file.'); return }

    setAnalysing(true)
    setError(null)

    try {
      const result = await analyzePdf({
        file,
        projectTitle:     title.trim()     || undefined,
        problemStatement: problem.trim()   || undefined,
        objectives:       objectives.trim() || undefined,
        proposedApproach: approach.trim()  || undefined,
        claimedResearchGap: gap.trim()     || undefined,
      })
      onResult(result)
      navigate('/literature/result')
    } catch (err) {
      const e = err as ApiError
      setError(e.detail ?? 'An unexpected error occurred.')
    } finally {
      setAnalysing(false)
    }
  }

  // ── render ────────────────────────────────────────────────────────────────
  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <h1 className={styles.title}>Literature Survey Verification</h1>
        <p className={styles.desc}>
          Upload your project report PDF. ReviewerLens will extract the literature
          survey, analyse citation quality, topic coverage, and objective alignment,
          then produce an evidence-backed assessment with a numerical score.
        </p>
      </div>

      <form onSubmit={handleSubmit} className={styles.form} noValidate>

        {/* Drop zone */}
        <div
          className={`${styles.dropzone} ${dragging ? styles.dragOver : ''} ${file ? styles.hasFile : ''}`}
          onDragOver={e => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          onClick={() => fileInput.current?.click()}
          role="button"
          tabIndex={0}
          aria-label="Click or drag to upload a PDF"
          onKeyDown={e => e.key === 'Enter' && fileInput.current?.click()}
        >
          <input
            ref={fileInput}
            type="file"
            accept=".pdf,application/pdf"
            className={styles.hiddenInput}
            onChange={onInputChange}
            aria-label="PDF file upload"
          />
          {file ? (
            <div className={styles.fileInfo}>
              <span className={styles.fileIcon} aria-hidden>📄</span>
              <div>
                <p className={styles.fileName}>{file.name}</p>
                <p className={styles.fileSize}>{(file.size / 1024).toFixed(0)} KB</p>
              </div>
              <button
                type="button"
                className={styles.removeBtn}
                onClick={e => { e.stopPropagation(); setFile(null) }}
                aria-label="Remove file"
              >✕</button>
            </div>
          ) : (
            <div className={styles.dropPrompt}>
              <span className={styles.dropIcon} aria-hidden>⬆</span>
              <p className={styles.dropMain}>Drag & drop your project PDF</p>
              <p className={styles.dropSub}>or click to browse — PDF only, max 50 MB</p>
            </div>
          )}
        </div>

        {/* Info box */}
        <div className={styles.infoBox}>
          <p className={styles.infoTitle}>What ReviewerLens extracts from your PDF:</p>
          <ul className={styles.infoList}>
            <li>Literature review section (automatic)</li>
            <li>Project title, objectives, problem statement, proposed approach</li>
            <li>Reference list and inline citations</li>
          </ul>
          <p className={styles.infoNote}>
            You can override any extracted field below if the automatic extraction
            was inaccurate.
          </p>
        </div>

        {/* Optional overrides */}
        <button
          type="button"
          className={styles.optionalToggle}
          onClick={() => setShowOptional(v => !v)}
          aria-expanded={showOptional}
        >
          {showOptional ? '▾' : '▸'} Optional: supply or override project context
        </button>

        {showOptional && (
          <div className={styles.optionalFields}>
            <label className={styles.fieldLabel}>
              Project title
              <input
                className={styles.input}
                value={title}
                onChange={e => setTitle(e.target.value)}
                placeholder="e.g. Smart Environmental Monitoring System"
              />
            </label>
            <label className={styles.fieldLabel}>
              Problem statement
              <textarea
                className={styles.textarea}
                value={problem}
                onChange={e => setProblem(e.target.value)}
                rows={3}
                placeholder="Brief description of the problem your project addresses…"
              />
            </label>
            <label className={styles.fieldLabel}>
              Project objectives
              <textarea
                className={styles.textarea}
                value={objectives}
                onChange={e => setObjectives(e.target.value)}
                rows={4}
                placeholder="One objective per line, e.g.&#10;Develop a real-time alert mechanism.&#10;Build an anomaly detection model."
              />
              <span className={styles.hint}>Enter one objective per line.</span>
            </label>
            <label className={styles.fieldLabel}>
              Proposed approach / solution
              <textarea
                className={styles.textarea}
                value={approach}
                onChange={e => setApproach(e.target.value)}
                rows={3}
                placeholder="Briefly describe your technical solution…"
              />
            </label>
            <label className={styles.fieldLabel}>
              Claimed research gap <span className={styles.optional}>(optional)</span>
              <textarea
                className={styles.textarea}
                value={gap}
                onChange={e => setGap(e.target.value)}
                rows={2}
                placeholder="State the research gap your project addresses, if applicable…"
              />
            </label>
          </div>
        )}

        {/* Error */}
        {error && (
          <div className={styles.error} role="alert">
            <span aria-hidden>⚠</span> {error}
          </div>
        )}

        {/* Submit */}
        <button
          type="submit"
          className={styles.submitBtn}
          disabled={analysing || !file}
          aria-busy={analysing}
        >
          {analysing
            ? <><span className={styles.spinner} aria-hidden /> Analysing…</>
            : 'Analyse Literature Survey'}
        </button>

        {analysing && (
          <p className={styles.analysisNote} role="status">
            Analysing your literature survey. This may take 30–90 seconds depending
            on document length and model availability.
          </p>
        )}
      </form>
    </div>
  )
}

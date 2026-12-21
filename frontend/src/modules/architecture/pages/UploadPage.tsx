/**
 * UploadPage — Agent 2 PDF upload experience.
 *
 * Accepts a research paper PDF for architecture diagram verification.
 * Calls the backend analyze-architecture endpoint and navigates to the result page.
 */
import { useState, useRef, type FormEvent, type DragEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { analyzeArchitecture, type ApiError } from '../services/agent2Api'
import type { ArchitectureAnalysisResponse } from '../types'
import styles from './UploadPage.module.css'

export function UploadPage({
  onResult,
}: {
  onResult: (r: ArchitectureAnalysisResponse) => void
}) {
  const navigate = useNavigate()

  // ── state ────────────────────────────────────────────────────────────────
  const [file, setFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [analysing, setAnalysing] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
    if (!file) {
      setError('Please select a PDF file.')
      return
    }

    setAnalysing(true)
    setError(null)

    try {
      const result = await analyzeArchitecture(file)
      onResult(result)
      navigate('/architecture/result')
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
        <h1 className={styles.title}>Architecture Diagram Verification</h1>
        <p className={styles.desc}>
          Upload a research paper PDF. ReviewerLens will detect all architecture
          diagrams, extract visual evidence using OCR and computer vision, and verify
          whether each diagram is consistent with the paper's architecture description
          using text-only LLM semantic reasoning.
        </p>
        <div className={styles.note}>
          <strong>Note:</strong> This analysis requires Tesseract OCR to be installed
          on the system. The LLM receives only structured JSON evidence, never the
          diagram images.
        </div>
      </div>

      <form onSubmit={handleSubmit} className={styles.form} noValidate>
        {/* Drop zone */}
        <div
          className={`${styles.dropZone} ${dragging ? styles.dragging : ''} ${
            file ? styles.hasFile : ''
          }`}
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          onClick={() => fileInput.current?.click()}
        >
          <input
            ref={fileInput}
            type="file"
            accept=".pdf,application/pdf"
            onChange={onInputChange}
            className={styles.hiddenInput}
            disabled={analysing}
          />

          {!file && (
            <>
              <svg className={styles.uploadIcon} viewBox="0 0 24 24" fill="none">
                <path
                  d="M7 18V15m5 3v-3m5 3v-3M4 12l8-8 8 8M4 12h16M4 12v8a2 2 0 002 2h12a2 2 0 002-2v-8"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
              <p className={styles.dropText}>
                <strong>Drop PDF here</strong> or click to browse
              </p>
              <p className={styles.dropHint}>Research paper with architecture diagrams</p>
            </>
          )}

          {file && (
            <>
              <svg className={styles.fileIcon} viewBox="0 0 24 24" fill="currentColor">
                <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8l-6-6z" />
                <path d="M14 2v6h6M16 13H8m8 4H8m2-8H8" stroke="#fff" strokeWidth="1" />
              </svg>
              <p className={styles.fileName}>{file.name}</p>
              <p className={styles.fileSize}>
                {(file.size / 1024 / 1024).toFixed(2)} MB
              </p>
            </>
          )}
        </div>

        {error && (
          <div className={styles.error} role="alert">
            <strong>Error:</strong> {error}
          </div>
        )}

        <button
          type="submit"
          disabled={!file || analysing}
          className={styles.submitBtn}
        >
          {analysing ? (
            <>
              <span className={styles.spinner} />
              Analyzing Architecture Diagrams...
            </>
          ) : (
            'Analyze Architecture'
          )}
        </button>

        {analysing && (
          <div className={styles.processingNote}>
            <p>
              <strong>Processing your document...</strong>
            </p>
            <p>
              This may take a few minutes depending on the number of diagrams detected.
              The system will:
            </p>
            <ol>
              <li>Extract PDF pages and detect architecture diagram candidates</li>
              <li>For each diagram: extract visual evidence using enhanced OCR</li>
              <li>Verify each diagram against the paper description using LLM</li>
            </ol>
          </div>
        )}
      </form>

      <div className={styles.info}>
        <h2>What happens during analysis?</h2>
        <div className={styles.steps}>
          <div className={styles.step}>
            <div className={styles.stepNumber}>1</div>
            <div className={styles.stepContent}>
              <h3>Diagram Detection</h3>
              <p>
                Identifies all architecture/system diagrams in the PDF by analyzing
                figure captions, surrounding text, and visual characteristics.
              </p>
            </div>
          </div>

          <div className={styles.step}>
            <div className={styles.stepNumber}>2</div>
            <div className={styles.stepContent}>
              <h3>Visual Evidence Extraction</h3>
              <p>
                Uses enhanced multi-strategy OCR and computer vision to extract
                component labels, bounding boxes, and connection evidence.
              </p>
            </div>
          </div>

          <div className={styles.step}>
            <div className={styles.stepNumber}>3</div>
            <div className={styles.stepContent}>
              <h3>Text-Only LLM Verification</h3>
              <p>
                The LLM receives ONLY structured JSON evidence (not images) and
                performs semantic verification against the paper's architecture
                description.
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

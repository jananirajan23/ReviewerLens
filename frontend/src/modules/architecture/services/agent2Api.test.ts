/**
 * Tests for Agent 2 API service.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { analyzeArchitecture, checkHealth } from './agent2Api'

// Mock fetch globally
const mockFetch = vi.fn()
global.fetch = mockFetch as any

describe('agent2Api', () => {
  beforeEach(() => {
    mockFetch.mockClear()
  })
  
  afterEach(() => {
    vi.restoreAllMocks()
  })
  
  describe('analyzeArchitecture', () => {
    it('sends POST request with file', async () => {
      const mockResponse = {
        filename: 'test.pdf',
        total_pages: 10,
        diagrams_detected: 1,
        diagram_analyses: [],
        pipeline_warnings: [],
        processing_summary: {}
      }
      
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockResponse
      })
      
      const file = new File(['test'], 'test.pdf', { type: 'application/pdf' })
      const result = await analyzeArchitecture(file)
      
      expect(mockFetch).toHaveBeenCalledTimes(1)
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/agent2/analyze-architecture',
        expect.objectContaining({
          method: 'POST',
          body: expect.any(FormData)
        })
      )
      expect(result).toEqual(mockResponse)
    })
    
    it('throws ApiError on HTTP error', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 400,
        json: async () => ({
          detail: {
            detail: 'Invalid PDF file',
            error_code: 'INVALID_PDF'
          }
        })
      })
      
      const file = new File(['test'], 'test.pdf', { type: 'application/pdf' })
      
      await expect(analyzeArchitecture(file)).rejects.toMatchObject({
        detail: 'Invalid PDF file',
        error_code: 'INVALID_PDF',
        status: 400
      })
    })
    
    it('handles network errors gracefully', async () => {
      mockFetch.mockRejectedValueOnce(new Error('Network error'))
      
      const file = new File(['test'], 'test.pdf', { type: 'application/pdf' })
      
      await expect(analyzeArchitecture(file)).rejects.toThrow()
    })
    
    it('handles non-JSON error responses', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: async () => {
          throw new Error('Not JSON')
        }
      })
      
      const file = new File(['test'], 'test.pdf', { type: 'application/pdf' })
      
      await expect(analyzeArchitecture(file)).rejects.toMatchObject({
        detail: 'HTTP 500',
        error_code: 'UNKNOWN',
        status: 500
      })
    })
  })
  
  describe('checkHealth', () => {
    it('fetches health status', async () => {
      const mockHealth = {
        agent2: 'available',
        services: {
          ocr: 'available',
          llm: 'configured'
        }
      }
      
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockHealth
      })
      
      const result = await checkHealth()
      
      expect(mockFetch).toHaveBeenCalledWith('/api/agent2/health')
      expect(result).toEqual(mockHealth)
    })
    
    it('throws on health check failure', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 503
      })
      
      await expect(checkHealth()).rejects.toThrow('Health check failed: HTTP 503')
    })
  })
})

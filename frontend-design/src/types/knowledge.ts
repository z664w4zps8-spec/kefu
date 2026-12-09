/** 知识库类型 */

export interface KnowledgeDocument {
  id: string
  content: string
  source: string
  metadata?: Record<string, unknown>
  created_at?: string
}

export interface DocumentCreateRequest {
  content: string
  source?: string
  metadata?: Record<string, unknown>
}

export interface DocumentUpdateRequest {
  content?: string
  source?: string
  metadata?: Record<string, unknown>
}

export interface SearchRequest {
  query: string
  top_k?: number
}

export interface SearchResult {
  id: string
  content: string
  source: string
  score: number
}

export interface SearchResponse {
  query: string
  results: SearchResult[]
  total: number
}

export interface UploadResponse {
  filename: string
  chunks: number
  doc_ids: string[]
}

export interface DocumentListResponse {
  documents: KnowledgeDocument[]
  total: number
  limit: number
  offset: number
}

export interface KnowledgeStatus {
  version: string
  pending: number
  previous_version: string | null
}

/** 知识库服务 */

import { get, post, put, del, apiClient, unwrapApiData } from '@/api/client'
import type {
  DocumentCreateRequest,
  DocumentUpdateRequest,
  SearchRequest,
  SearchResponse,
  UploadResponse,
  DocumentListResponse,
  KnowledgeStatus,
} from '@/types/knowledge'

export const knowledgeService = {
  status(): Promise<KnowledgeStatus> {
    return get('/kb/status')
  },
  publish(): Promise<KnowledgeStatus> {
    return post('/kb/publish')
  },
  discard(): Promise<KnowledgeStatus> {
    return post('/kb/discard')
  },
  rollback(): Promise<KnowledgeStatus> {
    return post('/kb/rollback')
  },

  list(limit = 50, offset = 0): Promise<DocumentListResponse> {
    return get<DocumentListResponse>('/kb/documents', { params: { limit, offset } })
  },

  create(data: DocumentCreateRequest): Promise<{ id: string; status: string }> {
    return post('/kb/documents', data)
  },

  update(id: string, data: DocumentUpdateRequest): Promise<{ id: string; status: string }> {
    return put(`/kb/documents/${id}`, data, { timeout: 120_000 })
  },

  delete(id: string): Promise<{ id: string; status: string }> {
    return del(`/kb/documents/${id}`, { timeout: 120_000 })
  },

  search(data: SearchRequest): Promise<SearchResponse> {
    return post<SearchResponse>('/kb/search', data)
  },

  rebuild(): Promise<{ status: string; document_count: number }> {
    return post('/kb/rebuild')
  },

  async upload(file: File): Promise<UploadResponse> {
    const formData = new FormData()
    formData.append('file', file)
    const response = await apiClient.post('/kb/upload', formData, {
      timeout: 120_000,
      headers: { 'Content-Type': 'multipart/form-data' },
      transformRequest: [
        (data, headers) => {
          if (typeof FormData !== 'undefined' && data instanceof FormData) {
            delete headers['Content-Type']
          }
          return data
        },
      ],
    })
    return unwrapApiData<UploadResponse>(response.data)
  },
}


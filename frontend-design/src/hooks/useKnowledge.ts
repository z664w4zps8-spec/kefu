/** 知识库 Hooks */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { knowledgeService } from '@/services/knowledge.service'
import type { DocumentCreateRequest, DocumentUpdateRequest } from '@/types/knowledge'

export function useDocuments(limit = 10, offset = 0, enabled = true) {
  return useQuery({
    queryKey: ['documents', limit, offset],
    queryFn: () => knowledgeService.list(limit, offset),
    staleTime: 15_000,
    enabled,
  })
}

export function useCreateDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: DocumentCreateRequest) => knowledgeService.create(data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useUpdateDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: DocumentUpdateRequest }) =>
      knowledgeService.update(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useDeleteDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => knowledgeService.delete(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useSearchKnowledge() {
  return useMutation({
    mutationFn: (data: { query: string; top_k?: number }) => knowledgeService.search(data),
  })
}

export function useRebuildIndex() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => knowledgeService.rebuild(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useUploadDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => knowledgeService.upload(file),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useKnowledgeStatus() {
  return useQuery({
    queryKey: ['knowledge-status'],
    queryFn: () => knowledgeService.status(),
  })
}

export function usePublishKnowledge() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => knowledgeService.publish(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useRollbackKnowledge() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => knowledgeService.rollback(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

export function useDiscardKnowledge() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => knowledgeService.discard(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      qc.invalidateQueries({ queryKey: ['knowledge-status'] })
    },
  })
}

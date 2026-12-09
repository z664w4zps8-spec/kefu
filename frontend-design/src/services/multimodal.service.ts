/** 多模态服务 */

import { post } from '@/api/client'
import type { TranscriptionResponse, ImageUnderstandingResponse, MultimodalChatResponse } from '@/types/multimodal'

export const multimodalService = {
  transcribe(audioFile: File): Promise<TranscriptionResponse> {
    const formData = new FormData()
    formData.append('file', audioFile)
    return post<TranscriptionResponse>('/multimodal/transcribe', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  understandImage(imageFile: File, prompt?: string): Promise<ImageUnderstandingResponse> {
    const formData = new FormData()
    formData.append('file', imageFile)
    if (prompt) formData.append('prompt', prompt)
    return post<ImageUnderstandingResponse>('/multimodal/understand', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  voiceChat(audioFile: File, userId = 'anonymous'): Promise<MultimodalChatResponse> {
    const formData = new FormData()
    formData.append('file', audioFile)
    formData.append('user_id', userId)
    return post<MultimodalChatResponse>('/multimodal/voice_chat', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  imageChat(imageFile: File, message: string, userId = 'anonymous'): Promise<MultimodalChatResponse> {
    const formData = new FormData()
    formData.append('file', imageFile)
    formData.append('message', message)
    formData.append('user_id', userId)
    return post<MultimodalChatResponse>('/multimodal/image_chat', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
}

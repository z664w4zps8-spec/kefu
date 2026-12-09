/** 多模态类型 */

export interface TranscriptionResponse {
  text: string
  language?: string
  duration_ms?: number
}

export interface ImageUnderstandingResponse {
  description: string
  objects?: string[]
  text?: string
}

export interface MultimodalChatResponse {
  response: string
  session_id: string
  intent?: string
}

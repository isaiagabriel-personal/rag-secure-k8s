// Formele datelor primite de la api.

export type KnowledgeBase = {
  id: string
  name: string
  // null: administrator care nu e membru al bazei.
  role: 'owner' | 'editor' | 'reader' | null
}

export type ConversationSummary = {
  id: string
  title: string
  updated_at: string
}

// Un fragment citat în răspuns. n e numărul folosit de model în text, ca [3].
export type Source = {
  n: number
  chunk_id: string
  document_id: string
  document_title: string
  page_no: number
  title: string
}

export type Message = {
  id: string
  // Bazele în care s-a căutat la această întrebare.
  kb_ids: string[]
  question: string
  answer: string
  sources: Source[]
}

export type VersionStatus =
  | 'uploaded'
  | 'ocr_running'
  | 'ocr_done'
  | 'quarantined'
  | 'indexing'
  | 'ready'
  | 'failed'

// Un document din lista unei baze, cu ultima lui versiune.
export type DocumentSummary = {
  id: string
  title: string
  created_at: string
  version: {
    id: string
    status: VersionStatus
    pages_count: number | null
    suspicious_pages: number
    // Paginile marcate de worker, cu motivele lor (coduri ca white_text).
    flagged_pages: { page_no: number; reasons: string[] }[]
  }
}

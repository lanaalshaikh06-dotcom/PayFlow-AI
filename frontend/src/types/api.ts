export type ApiLanguage = 'ar' | 'en';

export type RagAnswerStatus = 'answered' | 'insufficient_evidence';

export interface RagQueryRequest {
  question: string;
  top_k?: number;
  language?: ApiLanguage;
}

export interface Citation {
  document_id: string;
  document_title: string;
  version: string | null;
  section_id: string;
  section_title: string;
  language: string;
  chunk_id: string;
  score: number;
  source_filename: string;
  source_path: string;
}

export interface RagQueryResponse {
  answer: string;
  status: RagAnswerStatus;
  language: ApiLanguage;
  citations: Citation[];
  retrieved_chunk_ids: string[];
  model: string;
  provider: string;
}

export interface HealthResponse {
  status: 'ok';
  index_available: boolean;
  indexed_chunks: number;
  embedding_model: string;
  llm_provider: string;
  llm_model: string;
}

export type ApiErrorCode =
  | 'NETWORK'
  | 'TIMEOUT'
  | 'VALIDATION'
  | 'RATE_LIMITED'
  | 'SERVICE_UNAVAILABLE'
  | 'UPSTREAM_ERROR'
  | 'INVALID_RESPONSE'
  | 'CANCELLED'
  | 'HTTP_ERROR';

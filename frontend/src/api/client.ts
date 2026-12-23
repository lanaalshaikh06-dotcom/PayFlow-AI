import type {
  ApiErrorCode,
  Citation,
  HealthResponse,
  RagQueryRequest,
  RagQueryResponse,
} from '@/types/api';

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';
const DEFAULT_TIMEOUT_MS = 25000;
export const MAX_QUESTION_LENGTH = 2000;

export class ApiError extends Error {
  readonly code: ApiErrorCode;
  readonly status?: number;

  constructor(code: ApiErrorCode, message: string, status?: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

export interface ApiClientOptions {
  baseUrl?: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}

function getEnvBaseUrl(): string {
  const raw = (import.meta.env?.VITE_API_BASE_URL as string | undefined) ?? '';
  return raw.trim() || DEFAULT_API_BASE_URL;
}

function getEnvTimeoutMs(): number {
  const raw = Number(import.meta.env?.VITE_API_TIMEOUT_MS);
  if (Number.isFinite(raw) && raw > 0) {
    return raw;
  }
  return DEFAULT_TIMEOUT_MS;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isValidCitation(value: unknown): value is Citation {
  if (!isObject(value)) return false;
  return (
    typeof value.document_id === 'string' &&
    typeof value.document_title === 'string' &&
    (value.version === null || typeof value.version === 'string') &&
    typeof value.section_id === 'string' &&
    typeof value.section_title === 'string' &&
    typeof value.language === 'string' &&
    typeof value.chunk_id === 'string' &&
    typeof value.score === 'number' &&
    Number.isFinite(value.score) &&
    typeof value.source_filename === 'string' &&
    typeof value.source_path === 'string'
  );
}

function validateHealthResponse(payload: unknown): HealthResponse {
  if (
    !isObject(payload) ||
    payload.status !== 'ok' ||
    typeof payload.index_available !== 'boolean' ||
    typeof payload.indexed_chunks !== 'number' ||
    typeof payload.embedding_model !== 'string' ||
    typeof payload.llm_provider !== 'string' ||
    typeof payload.llm_model !== 'string'
  ) {
    throw new ApiError('INVALID_RESPONSE', 'Invalid health response format.');
  }
  return payload as unknown as HealthResponse;
}

function validateRagResponse(payload: unknown): RagQueryResponse {
  if (
    !isObject(payload) ||
    typeof payload.answer !== 'string' ||
    (payload.status !== 'answered' && payload.status !== 'insufficient_evidence') ||
    (payload.language !== 'ar' && payload.language !== 'en') ||
    !Array.isArray(payload.citations) ||
    !payload.citations.every(isValidCitation) ||
    !Array.isArray(payload.retrieved_chunk_ids) ||
    !payload.retrieved_chunk_ids.every((id) => typeof id === 'string') ||
    typeof payload.model !== 'string' ||
    typeof payload.provider !== 'string'
  ) {
    throw new ApiError('INVALID_RESPONSE', 'Invalid policy response format.');
  }
  return payload as unknown as RagQueryResponse;
}

function mapHttpStatusToCode(status: number): ApiErrorCode {
  if (status === 400 || status === 422) return 'VALIDATION';
  if (status === 429) return 'RATE_LIMITED';
  if (status === 503) return 'SERVICE_UNAVAILABLE';
  if (status === 504) return 'TIMEOUT';
  if (status === 502) return 'UPSTREAM_ERROR';
  return 'HTTP_ERROR';
}

export class PayFlowApiClient {
  readonly baseUrl: string;
  readonly timeoutMs: number;
  private readonly fetchImpl: typeof fetch;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? getEnvBaseUrl()).replace(/\/+$/, '');
    this.timeoutMs = options.timeoutMs ?? getEnvTimeoutMs();
    this.fetchImpl = options.fetchImpl ?? ((...args) => fetch(...args));
  }

  private async requestJson<T>(
    path: string,
    init: RequestInit,
    validate: (data: unknown) => T,
    externalSignal?: AbortSignal,
  ): Promise<T> {
    const controller = new AbortController();
    let timedOut = false;

    const timeoutId = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, this.timeoutMs);

    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) {
        clearTimeout(timeoutId);
        throw new ApiError('CANCELLED', 'Request was cancelled.');
      }
      externalSignal.addEventListener('abort', onExternalAbort, { once: true });
    }

    try {
      const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        ...init,
        signal: controller.signal,
        headers: {
          Accept: 'application/json',
          ...(init.headers ?? {}),
        },
      });

      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try {
          const errBody = await response.json();
          if (isObject(errBody) && typeof errBody.detail === 'string') {
            detail = errBody.detail;
          }
        } catch {
          // Ignore non-JSON error body
        }
        throw new ApiError(mapHttpStatusToCode(response.status), detail, response.status);
      }

      let data: unknown;
      try {
        data = await response.json();
      } catch {
        throw new ApiError('INVALID_RESPONSE', 'Response body is not valid JSON.');
      }

      return validate(data);
    } catch (error) {
      if (error instanceof ApiError) {
        throw error;
      }
      if (timedOut) {
        throw new ApiError('TIMEOUT', 'The request timed out.');
      }
      if (externalSignal?.aborted) {
        throw new ApiError('CANCELLED', 'Request was cancelled.');
      }
      throw new ApiError('NETWORK', 'Unable to reach the PayFlow backend API.');
    } finally {
      clearTimeout(timeoutId);
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort);
      }
    }
  }

  getHealth(signal?: AbortSignal): Promise<HealthResponse> {
    return this.requestJson('/health', { method: 'GET' }, validateHealthResponse, signal);
  }

  askPolicyQuestion(
    payload: RagQueryRequest,
    signal?: AbortSignal,
  ): Promise<RagQueryResponse> {
    const question = payload.question.trim();
    if (!question) {
      return Promise.reject(new ApiError('VALIDATION', 'Question must not be empty.'));
    }
    if (question.length > MAX_QUESTION_LENGTH) {
      return Promise.reject(
        new ApiError(
          'VALIDATION',
          `Question exceeds maximum length of ${MAX_QUESTION_LENGTH} characters.`,
        ),
      );
    }

    const body: RagQueryRequest = {
      question,
      ...(payload.top_k !== undefined ? { top_k: payload.top_k } : {}),
      ...(payload.language !== undefined ? { language: payload.language } : {}),
    };

    return this.requestJson(
      '/api/v1/rag/ask',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      validateRagResponse,
      signal,
    );
  }
}

export const apiClient = new PayFlowApiClient();

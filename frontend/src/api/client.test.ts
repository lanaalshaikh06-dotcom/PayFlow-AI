import { describe, expect, it, vi } from 'vitest';
import { ApiError, MAX_QUESTION_LENGTH, PayFlowApiClient } from './client';

const sampleHealth = {
  status: 'ok' as const,
  index_available: true,
  indexed_chunks: 44,
  embedding_model: 'emb-model-v1',
  llm_provider: 'server-provider',
  llm_model: 'server-model',
};

const sampleRagResponse = {
  answer: 'Internal wallet transfers cost $0.50 [E1].',
  status: 'answered' as const,
  language: 'en' as const,
  citations: [
    {
      document_id: 'POL-FEES',
      document_title: 'Fees & Limits Policy',
      version: 'v1.0',
      section_id: 'POL-FEES-2',
      section_title: '[POL-FEES-2] Transaction fees',
      language: 'en',
      chunk_id: 'policies_en__s2.2__c000',
      score: 0.87,
      source_filename: 'policies_en.md',
      source_path: 'backend/kb/policies_en.md',
    },
  ],
  retrieved_chunk_ids: ['policies_en__s2.2__c000'],
  model: 'server-model',
  provider: 'server-provider',
};

describe('PayFlowApiClient', () => {
  it('validates and returns /health responses', async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(sampleHealth), { status: 200 }),
    );
    const client = new PayFlowApiClient({
      baseUrl: 'http://127.0.0.1:8000/',
      fetchImpl: mockFetch as typeof fetch,
    });

    const result = await client.getHealth();
    expect(result).toEqual(sampleHealth);
    expect(mockFetch).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/health',
      expect.objectContaining({ method: 'GET' }),
    );
  });

  it('sends real POST /api/v1/rag/ask payload and validates citations', async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(sampleRagResponse), { status: 200 }),
    );
    const client = new PayFlowApiClient({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl: mockFetch as typeof fetch,
    });

    const result = await client.askPolicyQuestion({ question: '  What are the transfer fees?  ' });
    expect(result.status).toBe('answered');
    expect(result.citations).toHaveLength(1);
    expect(result.citations[0].section_id).toBe('POL-FEES-2');

    const [, init] = mockFetch.mock.calls[0];
    expect(init.method).toBe('POST');
    expect(JSON.parse(init.body as string)).toEqual({
      question: 'What are the transfer fees?',
    });
  });

  it('rejects blank and oversized questions before network calls', async () => {
    const mockFetch = vi.fn();
    const client = new PayFlowApiClient({ fetchImpl: mockFetch as typeof fetch });

    await expect(client.askPolicyQuestion({ question: '   ' })).rejects.toMatchObject({
      code: 'VALIDATION',
    });
    await expect(
      client.askPolicyQuestion({ question: 'x'.repeat(MAX_QUESTION_LENGTH + 1) }),
    ).rejects.toMatchObject({ code: 'VALIDATION' });
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('maps HTTP errors and malformed responses accurately', async () => {
    const cases: Array<[number, string]> = [
      [429, 'RATE_LIMITED'],
      [502, 'UPSTREAM_ERROR'],
      [503, 'SERVICE_UNAVAILABLE'],
      [504, 'TIMEOUT'],
      [422, 'VALIDATION'],
    ];

    for (const [status, expectedCode] of cases) {
      const mockFetch = vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'error detail' }), { status }),
      );
      const client = new PayFlowApiClient({ fetchImpl: mockFetch as typeof fetch });
      await expect(client.askPolicyQuestion({ question: 'fees?' })).rejects.toMatchObject({
        code: expectedCode,
        status,
      });
    }

    const badJsonFetch = vi.fn().mockResolvedValue(new Response('not-json', { status: 200 }));
    const badClient = new PayFlowApiClient({ fetchImpl: badJsonFetch as typeof fetch });
    await expect(badClient.getHealth()).rejects.toBeInstanceOf(ApiError);
    await expect(badClient.getHealth()).rejects.toMatchObject({ code: 'INVALID_RESPONSE' });

    const badSchemaFetch = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ answer: 'ok' }), { status: 200 }));
    const schemaClient = new PayFlowApiClient({ fetchImpl: badSchemaFetch as typeof fetch });
    await expect(schemaClient.askPolicyQuestion({ question: 'fees?' })).rejects.toMatchObject({
      code: 'INVALID_RESPONSE',
    });
  });

  it('handles network failures and timeouts cleanly', async () => {
    const failingFetch = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));
    const netClient = new PayFlowApiClient({ fetchImpl: failingFetch as typeof fetch });
    await expect(netClient.getHealth()).rejects.toMatchObject({ code: 'NETWORK' });

    const slowFetch = vi.fn((_url: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => {
          reject(new DOMException('Aborted', 'AbortError'));
        });
      });
    });
    const timeoutClient = new PayFlowApiClient({
      timeoutMs: 15,
      fetchImpl: slowFetch as typeof fetch,
    });
    await expect(timeoutClient.getHealth()).rejects.toMatchObject({ code: 'TIMEOUT' });
  });
});

import { useCallback, useEffect, useRef, useState } from 'react';
import { apiClient, ApiError, type PayFlowApiClient } from '@/api/client';
import type {
  ApiErrorCode,
  ApiLanguage,
  Citation,
  RagAnswerStatus,
} from '@/types/api';

export interface ChatMessageItem {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  createdAt: string;
  status?: RagAnswerStatus | 'error';
  language?: ApiLanguage;
  citations?: Citation[];
  retrievedChunkIds?: string[];
  model?: string;
  provider?: string;
  errorCode?: ApiErrorCode;
  retryQuestion?: string;
}

export interface ChatConversation {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messages: ChatMessageItem[];
}

const SESSION_KEY = 'payflow_session_conversations';

function createId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

export function deriveConversationTitle(question: string): string {
  const compact = question.replace(/\s+/g, ' ').trim();
  if (compact.length <= 42) return compact;
  return `${compact.slice(0, 42).trim()}…`;
}

export function createEmptyConversation(): ChatConversation {
  const now = new Date().toISOString();
  return {
    id: createId('conv'),
    title: '',
    createdAt: now,
    updatedAt: now,
    messages: [],
  };
}

export function appendMessage(
  conversations: ChatConversation[],
  conversationId: string,
  message: ChatMessageItem,
): ChatConversation[] {
  return conversations.map((conv) => {
    if (conv.id !== conversationId) return conv;
    const isFirstUser = message.role === 'user' && !conv.title;
    return {
      ...conv,
      title: isFirstUser ? deriveConversationTitle(message.content) : conv.title,
      updatedAt: message.createdAt,
      messages: [...conv.messages, message],
    };
  });
}

function loadSessionConversations(): ChatConversation[] {
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is ChatConversation =>
        typeof item === 'object' &&
        item !== null &&
        typeof item.id === 'string' &&
        typeof item.title === 'string' &&
        Array.isArray(item.messages),
    );
  } catch {
    return [];
  }
}

function persistSessionConversations(conversations: ChatConversation[]): void {
  try {
    const nonEmpty = conversations.filter((c) => c.messages.length > 0).slice(0, 20);
    window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(nonEmpty));
  } catch {
    // Ignore storage quota/access errors
  }
}

export function useChatSession(client: PayFlowApiClient = apiClient) {
  const [conversations, setConversations] = useState<ChatConversation[]>(() => {
    const loaded = loadSessionConversations();
    if (loaded.length > 0) return loaded;
    return [createEmptyConversation()];
  });
  const [activeId, setActiveId] = useState<string>(() => conversations[0].id);
  const [isSending, setIsSending] = useState(false);

  const inflightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    persistSessionConversations(conversations);
  }, [conversations]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const activeConversation =
    conversations.find((c) => c.id === activeId) ?? conversations[0];

  const startNewConversation = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    inflightRef.current = false;
    setIsSending(false);

    setConversations((prev) => {
      const current = prev.find((c) => c.id === activeId);
      if (current && current.messages.length === 0) {
        return prev;
      }
      const fresh = createEmptyConversation();
      setActiveId(fresh.id);
      return [fresh, ...prev];
    });
  }, [activeId]);

  const selectConversation = useCallback((id: string) => {
    abortRef.current?.abort();
    abortRef.current = null;
    inflightRef.current = false;
    setIsSending(false);
    setActiveId(id);
  }, []);

  const sendQuestion = useCallback(
    async (rawQuestion: string, options?: { isRetry?: boolean }) => {
      const question = rawQuestion.trim();
      if (!question || inflightRef.current) return;

      const targetId = activeConversation.id;
      inflightRef.current = true;
      setIsSending(true);

      const controller = new AbortController();
      abortRef.current = controller;

      if (!options?.isRetry) {
        const userMsg: ChatMessageItem = {
          id: createId('msg'),
          role: 'user',
          content: question,
          createdAt: new Date().toISOString(),
        };
        setConversations((prev) => appendMessage(prev, targetId, userMsg));
      }

      try {
        const response = await client.askPolicyQuestion(
          { question },
          controller.signal,
        );
        const assistantMsg: ChatMessageItem = {
          id: createId('msg'),
          role: 'assistant',
          content: response.answer,
          createdAt: new Date().toISOString(),
          status: response.status,
          language: response.language,
          citations: response.citations,
          retrievedChunkIds: response.retrieved_chunk_ids,
          model: response.model,
          provider: response.provider,
        };
        setConversations((prev) => appendMessage(prev, targetId, assistantMsg));
      } catch (err) {
        const code: ApiErrorCode = err instanceof ApiError ? err.code : 'NETWORK';
        if (code === 'CANCELLED') {
          return;
        }
        const errMsg: ChatMessageItem = {
          id: createId('msg'),
          role: 'assistant',
          content: '',
          createdAt: new Date().toISOString(),
          status: 'error',
          errorCode: code,
          retryQuestion: question,
        };
        setConversations((prev) => appendMessage(prev, targetId, errMsg));
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
          inflightRef.current = false;
          setIsSending(false);
        }
      }
    },
    [activeConversation.id, client],
  );

  return {
    conversations,
    activeConversation,
    isSending,
    startNewConversation,
    selectConversation,
    sendQuestion,
  };
}

import { describe, expect, it } from 'vitest';
import {
  appendMessage,
  createEmptyConversation,
  deriveConversationTitle,
} from './chatStore';

describe('chatStore helpers', () => {
  it('truncates long titles cleanly and keeps short ones intact', () => {
    expect(deriveConversationTitle('  What are the transfer fees?  ')).toBe(
      'What are the transfer fees?',
    );
    const longQ = 'كم تستغرق عملية استرداد المبلغ بعد الموافقة على الطلب من قبل فريق الدعم؟';
    const title = deriveConversationTitle(longQ);
    expect(title.endsWith('…')).toBe(true);
    expect(title.length).toBeLessThanOrEqual(43);
  });

  it('sets conversation title from first user message and preserves message order', () => {
    const conv = createEmptyConversation();
    const afterUser = appendMessage([conv], conv.id, {
      id: 'm1',
      role: 'user',
      content: 'قديش رسوم التحويل؟',
      createdAt: '2026-12-23T08:00:00.000Z',
    });
    expect(afterUser[0].title).toBe('قديش رسوم التحويل؟');
    expect(afterUser[0].messages).toHaveLength(1);

    const afterAssistant = appendMessage(afterUser, conv.id, {
      id: 'm2',
      role: 'assistant',
      content: 'رسوم التحويل الداخلي 0.50 دولار [E1].',
      createdAt: '2026-12-23T08:00:01.000Z',
      status: 'answered',
      language: 'ar',
      citations: [],
    });
    expect(afterAssistant[0].title).toBe('قديش رسوم التحويل؟');
    expect(afterAssistant[0].messages.map((m) => m.id)).toEqual(['m1', 'm2']);
  });
});

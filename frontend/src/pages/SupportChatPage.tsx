import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from 'react';
import {
  History,
  MessageSquarePlus,
  SendHorizontal,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { MAX_QUESTION_LENGTH } from '@/api/client';
import { MessageBubble, TypingBubble } from '@/components/chat/MessageBubble';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { useChatSession } from '@/state/chatStore';
import { cn } from '@/utils/cn';

export function SupportChatPage() {
  const { t, i18n } = useTranslation();
  const {
    conversations,
    activeConversation,
    isSending,
    startNewConversation,
    selectConversation,
    sendQuestion,
  } = useChatSession();

  const [draft, setDraft] = useState('');
  const [validationError, setValidationError] = useState<string | null>(null);
  const [showHistoryMobile, setShowHistoryMobile] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);

  const suggestedQuestions = t('chat.suggested', { returnObjects: true }) as string[];
  const historyItems = conversations.filter((c) => c.messages.length > 0);
  const hasMessages = activeConversation.messages.length > 0;

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [activeConversation.messages.length, isSending]);

  const submitQuestion = async (raw: string, isRetry = false) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setValidationError(t('chat.validationEmpty'));
      return;
    }
    if (trimmed.length > MAX_QUESTION_LENGTH) {
      setValidationError(t('chat.validationTooLong', { max: MAX_QUESTION_LENGTH }));
      return;
    }
    if (isSending) return;

    setValidationError(null);
    if (!isRetry) {
      setDraft('');
    }
    await sendQuestion(trimmed, { isRetry });
  };

  const handleFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitQuestion(draft);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void submitQuestion(draft);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      {/* Main Chat Column */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {/* Page Header */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
          <div className="min-w-0">
            <h1 className="text-base font-semibold tracking-tight text-navy-900">
              {t('chat.pageTitle')}
            </h1>
            <p className="mt-0.5 truncate text-xs text-slate-500">
              {t('chat.pageSubtitle')}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              className="lg:hidden"
              onClick={() => setShowHistoryMobile((v) => !v)}
            >
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t('chat.historyTitle')}</span>
            </Button>
            <Button variant="navy" size="sm" onClick={startNewConversation}>
              <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t('chat.newConversation')}</span>
            </Button>
          </div>
        </div>

        {/* Mobile session history drawer */}
        {showHistoryMobile && (
          <div className="border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              {t('chat.historyTitle')}
            </p>
            {historyItems.length === 0 ? (
              <p className="text-xs text-slate-400">{t('chat.historyEmpty')}</p>
            ) : (
              <div className="flex flex-col gap-1">
                {historyItems.map((conv) => (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => {
                      selectConversation(conv.id);
                      setShowHistoryMobile(false);
                    }}
                    className={cn(
                      'rounded-lg px-2.5 py-2 text-start text-xs transition-colors cursor-pointer',
                      conv.id === activeConversation.id
                        ? 'bg-navy-50 text-navy-900 font-medium'
                        : 'text-slate-600 hover:bg-slate-50',
                    )}
                  >
                    <div className="bidi-text truncate">{conv.title}</div>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Messages / Welcome Area */}
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
            {!hasMessages ? (
              <div className="py-6 sm:py-10">
                <Card className="p-6 sm:p-8">
                  <div className="mb-4 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-teal-50 text-teal-700 ring-1 ring-teal-200">
                    <Sparkles className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <h2 className="text-lg font-semibold tracking-tight text-navy-900">
                    {t('chat.welcomeTitle')}
                  </h2>
                  <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-600">
                    {t('chat.welcomeBody')}
                  </p>

                  <div className="mt-6">
                    <p className="mb-2.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                      {t('chat.suggestedTitle')}
                    </p>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {suggestedQuestions.map((question) => (
                        <button
                          key={question}
                          type="button"
                          disabled={isSending}
                          onClick={() => void submitQuestion(question)}
                          dir="auto"
                          className="bidi-text rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-start text-xs font-medium text-navy-900 transition-colors hover:border-teal-300 hover:bg-teal-50/50 cursor-pointer disabled:opacity-50"
                        >
                          {question}
                        </button>
                      ))}
                    </div>
                  </div>
                </Card>
              </div>
            ) : (
              <>
                {activeConversation.messages.map((msg) => (
                  <MessageBubble
                    key={msg.id}
                    message={msg}
                    disableRetry={isSending}
                    onRetry={(q) => void submitQuestion(q, true)}
                  />
                ))}
                {isSending && <TypingBubble />}
                <div ref={endRef} />
              </>
            )}
          </div>
        </div>

        {/* Input Composer */}
        <div className="shrink-0 border-t border-slate-200 bg-white px-4 py-3 sm:px-6">
          <form onSubmit={handleFormSubmit} className="mx-auto w-full max-w-3xl space-y-2">
            <div className="flex items-end gap-2 rounded-xl border border-slate-200 bg-slate-50 p-2 focus-within:border-teal-600 focus-within:bg-white focus-within:ring-2 focus-within:ring-teal-600/15 transition-colors">
              <textarea
                rows={2}
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value);
                  if (validationError) setValidationError(null);
                }}
                onKeyDown={handleKeyDown}
                placeholder={t('chat.inputPlaceholder')}
                dir="auto"
                disabled={isSending}
                maxLength={MAX_QUESTION_LENGTH + 50}
                aria-label={t('chat.inputPlaceholder')}
                className="bidi-text max-h-36 min-h-[44px] flex-1 resize-y bg-transparent px-2 py-1 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:opacity-60"
              />
              <Button
                type="submit"
                variant="primary"
                disabled={isSending || draft.trim().length === 0}
                className="shrink-0"
              >
                <SendHorizontal
                  className={cn('h-4 w-4', i18n.language === 'ar' && 'rotate-180')}
                  aria-hidden="true"
                />
                <span>{t('chat.send')}</span>
              </Button>
            </div>

            {validationError && (
              <p role="alert" className="text-xs font-medium text-rose-700">
                {validationError}
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
              <span className="flex items-center gap-1.5">
                <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-teal-700" aria-hidden="true" />
                <span>{t('chat.trackingNote')}</span>
              </span>
              <span className="font-mono tabular-nums text-slate-400">
                {t('chat.charCount', { count: draft.length, max: MAX_QUESTION_LENGTH })}
              </span>
            </div>
            <p className="text-[11px] text-slate-400">{t('chat.inputHint')}</p>
          </form>
        </div>
      </div>

      {/* Desktop Session History Rail */}
      <aside className="hidden w-72 shrink-0 flex-col border-s border-slate-200 bg-white lg:flex">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <History className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t('chat.historyTitle')}</span>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-3">
          {historyItems.length === 0 ? (
            <p className="px-2 py-4 text-center text-xs text-slate-400">
              {t('chat.historyEmpty')}
            </p>
          ) : (
            <div className="space-y-1">
              {historyItems.map((conv) => {
                const isActive = conv.id === activeConversation.id;
                return (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => selectConversation(conv.id)}
                    className={cn(
                      'w-full rounded-lg border px-3 py-2.5 text-start transition-colors cursor-pointer',
                      isActive
                        ? 'border-teal-200 bg-teal-50/60 text-navy-900'
                        : 'border-transparent hover:border-slate-200 hover:bg-slate-50 text-slate-700',
                    )}
                  >
                    <div className="bidi-text truncate text-xs font-medium">{conv.title}</div>
                    <div className="mt-1 text-[11px] text-slate-400">
                      {t('chat.messagesCount', { count: conv.messages.length })}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

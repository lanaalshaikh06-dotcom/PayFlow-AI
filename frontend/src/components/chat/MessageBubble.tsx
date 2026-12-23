import { AlertTriangle, CheckCircle2, RotateCcw, ShieldAlert, User } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { CitationCard } from '@/components/chat/CitationCard';
import type { ChatMessageItem } from '@/state/chatStore';
import { cn } from '@/utils/cn';

export interface MessageBubbleProps {
  message: ChatMessageItem;
  onRetry?: (question: string) => void;
  disableRetry?: boolean;
}

function formatTime(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString(locale === 'ar' ? 'ar' : 'en-US', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function MessageBubble({ message, onRetry, disableRetry }: MessageBubbleProps) {
  const { t, i18n } = useTranslation();
  const isUser = message.role === 'user';
  const timeLabel = formatTime(message.createdAt, i18n.language);

  if (isUser) {
    return (
      <div className="flex justify-end gap-2.5">
        <div className="max-w-[85%] sm:max-w-[75%]">
          <div className="mb-1 flex items-center justify-end gap-2 text-[11px] text-slate-500">
            <span className="font-medium text-slate-700">{t('chat.userLabel')}</span>
            {timeLabel && <span>{timeLabel}</span>}
          </div>
          <div
            dir="auto"
            className="bidi-text rounded-2xl rounded-se-sm bg-navy-900 px-4 py-2.5 text-sm leading-relaxed text-white shadow-[var(--shadow-subtle)] whitespace-pre-wrap"
          >
            {message.content}
          </div>
        </div>
        <div className="mt-5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-navy-100 text-navy-800">
          <User className="h-4 w-4" aria-hidden="true" />
        </div>
      </div>
    );
  }

  const isError = message.status === 'error';
  const isAbstained = message.status === 'insufficient_evidence';
  const isMock = message.provider?.toLowerCase() === 'mock';
  const citations = message.citations ?? [];

  return (
    <div className="flex justify-start gap-2.5">
      <div
        className={cn(
          'mt-5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-bold',
          isError
            ? 'border-rose-200 bg-rose-50 text-rose-700'
            : isAbstained
              ? 'border-amber-200 bg-amber-50 text-amber-700'
              : 'border-teal-200 bg-teal-50 text-teal-800',
        )}
      >
        {isError ? (
          <AlertTriangle className="h-4 w-4" aria-hidden="true" />
        ) : isAbstained ? (
          <ShieldAlert className="h-4 w-4" aria-hidden="true" />
        ) : (
          'PF'
        )}
      </div>

      <div className="min-w-0 max-w-[90%] flex-1 sm:max-w-[82%]">
        <div className="mb-1 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
          <span className="font-semibold text-navy-900">{t('chat.assistantLabel')}</span>
          {timeLabel && <span>{timeLabel}</span>}
          {!isError && message.status === 'answered' && (
            <Badge tone="success">
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              {t('chat.statusAnswered')}
            </Badge>
          )}
          {!isError && isAbstained && (
            <Badge tone="warning">
              <ShieldAlert className="h-3 w-3" aria-hidden="true" />
              {t('chat.statusAbstained')}
            </Badge>
          )}
          {isMock && <Badge tone="teal">{t('chat.mockBadge')}</Badge>}
        </div>

        <div
          className={cn(
            'rounded-2xl rounded-ss-sm border bg-white px-4 py-3 shadow-[var(--shadow-subtle)]',
            isError
              ? 'border-rose-200 bg-rose-50/50'
              : isAbstained
                ? 'border-amber-200 bg-amber-50/30'
                : 'border-slate-200',
          )}
        >
          {isError ? (
            <div className="space-y-2.5">
              <p className="text-sm text-rose-800">
                {t(`chat.errors.${message.errorCode ?? 'HTTP_ERROR'}`)}
              </p>
              {message.retryQuestion && onRetry && (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={disableRetry}
                  onClick={() => onRetry(message.retryQuestion!)}
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  {t('chat.retry')}
                </Button>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              <p
                dir={message.language === 'ar' ? 'rtl' : 'ltr'}
                className="bidi-text text-sm leading-relaxed text-slate-800 whitespace-pre-wrap"
              >
                {message.content}
              </p>

              {citations.length > 0 && (
                <div className="space-y-1.5 border-t border-slate-100 pt-2.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    {t('chat.citationsTitle', { count: citations.length })}
                  </p>
                  <div className="space-y-1.5">
                    {citations.map((citation, idx) => (
                      <CitationCard
                        key={`${message.id}-${citation.chunk_id}`}
                        citation={citation}
                        index={idx}
                      />
                    ))}
                  </div>
                </div>
              )}

              {message.provider && message.model && (
                <p className="border-t border-slate-100 pt-2 font-mono text-[10px] text-slate-400">
                  {t('chat.modelMeta', {
                    provider: message.provider,
                    model: message.model,
                  })}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function TypingBubble() {
  const { t } = useTranslation();
  return (
    <div className="flex justify-start gap-2.5" aria-live="polite">
      <div className="mt-5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-teal-200 bg-teal-50 text-xs font-bold text-teal-800">
        PF
      </div>
      <div>
        <div className="mb-1 text-[11px] font-semibold text-navy-900">
          {t('chat.assistantLabel')}
        </div>
        <div className="inline-flex items-center gap-2 rounded-2xl rounded-ss-sm border border-slate-200 bg-white px-4 py-3 shadow-[var(--shadow-subtle)]">
          <div className="flex items-center gap-1" aria-hidden="true">
            <span className="typing-dot h-2 w-2 rounded-full bg-teal-600" />
            <span className="typing-dot h-2 w-2 rounded-full bg-teal-600" />
            <span className="typing-dot h-2 w-2 rounded-full bg-teal-600" />
          </div>
          <span className="text-xs text-slate-500">{t('chat.sending')}</span>
        </div>
      </div>
    </div>
  );
}

import { useState } from 'react';
import { ChevronDown, ChevronUp, FileText } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/Badge';
import type { Citation } from '@/types/api';

export interface CitationCardProps {
  citation: Citation;
  index: number;
}

export function CitationCard({ citation, index }: CitationCardProps) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/70 transition-colors hover:border-slate-300">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className="flex w-full items-center justify-between gap-3 px-3 py-2 text-start cursor-pointer"
      >
        <div className="flex min-w-0 items-center gap-2">
          <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-navy-900 px-1.5 font-mono text-[10px] font-semibold text-white">
            E{index + 1}
          </span>
          <FileText className="h-3.5 w-3.5 shrink-0 text-teal-700" aria-hidden="true" />
          <span className="bidi-text truncate text-xs font-medium text-slate-800">
            {citation.section_title}
          </span>
          <Badge tone="navy" className="hidden sm:inline-flex font-mono">
            {citation.section_id}
          </Badge>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <span className="text-[11px] font-medium text-slate-500 tabular-nums">
            {citation.score.toFixed(2)}
          </span>
          {expanded ? (
            <ChevronUp className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
          )}
        </div>
      </button>

      {expanded && (
        <div className="border-t border-slate-200 px-3 py-2.5 text-xs text-slate-600">
          <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-2">
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationDoc')}
              </dt>
              <dd className="bidi-text text-slate-800">{citation.document_title}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationSection')}
              </dt>
              <dd className="font-mono text-slate-800">{citation.section_id}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationVersion')}
              </dt>
              <dd className="font-mono text-slate-800">{citation.version ?? '—'}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationLanguage')}
              </dt>
              <dd className="uppercase text-slate-800">{citation.language}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationRelevance')}
              </dt>
              <dd className="font-mono tabular-nums text-slate-800">
                {citation.score.toFixed(4)}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationSource')}
              </dt>
              <dd className="font-mono text-slate-800">{citation.source_filename}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {t('chat.citationChunkId')}
              </dt>
              <dd className="break-all font-mono text-[11px] text-slate-700">
                {citation.chunk_id}
              </dd>
            </div>
          </dl>
        </div>
      )}
    </div>
  );
}

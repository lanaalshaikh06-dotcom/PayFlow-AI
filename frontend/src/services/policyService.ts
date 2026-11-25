import type { PolicyDocument, PolicySection } from '@/types/domain';
import { policyDocuments } from '@/mock/policies';

export function getDocument(id: string): PolicyDocument | undefined {
  return policyDocuments.find((d) => d.id === id);
}

/** Accepts either a section id (POL-FEES-2) and returns the section with its parent document. */
export function getSection(sectionId: string): { document: PolicyDocument; section: PolicySection } | undefined {
  for (const document of policyDocuments) {
    const section = document.sections.find((s) => s.id === sectionId);
    if (section) return { document, section };
  }
  return undefined;
}

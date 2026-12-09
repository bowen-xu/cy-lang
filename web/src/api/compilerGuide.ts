import type { SourceReference, SourceSnippetResponse } from '@/types/compilerGuide';

import { apiClient } from './client';

export async function loadSourceSnippet(reference: SourceReference): Promise<SourceSnippetResponse> {
  const response = await apiClient.get<SourceSnippetResponse>('/source-snippet', {
    params: {
      commit: reference.commit,
      path: reference.path,
      start: reference.startLine,
      end: reference.endLine,
      id: reference.id,
      label: reference.label,
      note: reference.note
    }
  });
  return response.data;
}

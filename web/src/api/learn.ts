import { apiClient } from './client';
import type {
  HighlightRequest,
  HighlightResult,
  LessonExample,
  LessonCodeFenceHighlight,
  LessonListItem,
  RunRequest,
  RunResult,
  SaveUserCodeRequest,
  SaveUserCodeResult
} from '@/types/learn';

export async function fetchExamples(): Promise<LessonListItem[]> {
  const response = await apiClient.get<LessonListItem[]>('/examples');
  return response.data;
}

export async function fetchExample(exampleId: string): Promise<LessonExample> {
  const response = await apiClient.get<LessonExample>(`/examples/${encodeURIComponent(exampleId)}`);
  return response.data;
}

export async function fetchExampleHighlights(exampleId: string): Promise<LessonCodeFenceHighlight[]> {
  const response = await apiClient.get<LessonCodeFenceHighlight[]>(`/examples/${encodeURIComponent(exampleId)}/highlights`);
  return response.data;
}

export async function runCyCode(payload: RunRequest): Promise<RunResult> {
  const response = await apiClient.post<RunResult>('/run', payload);
  return response.data;
}

export async function saveUserCode(payload: SaveUserCodeRequest): Promise<SaveUserCodeResult> {
  const response = await apiClient.post<SaveUserCodeResult>('/user-code/save', payload);
  return response.data;
}

export async function fetchCyHighlight(payload: HighlightRequest): Promise<HighlightResult> {
  const response = await apiClient.post<HighlightResult>('/highlight', payload);
  return response.data;
}

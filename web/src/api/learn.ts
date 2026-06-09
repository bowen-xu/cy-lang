import { apiClient } from './client';
import type { LessonExample, RunRequest, RunResult, SaveUserCodeRequest, SaveUserCodeResult } from '@/types/learn';

export async function fetchExamples(): Promise<LessonExample[]> {
  const response = await apiClient.get<LessonExample[]>('/examples');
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

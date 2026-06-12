import { apiClient } from './client';
import type {
  ProfilerArtifactRef,
  ProfilerProfile,
  ProfilerRunSummary,
  ProfilerSnapshot,
  RunProfilerPayload,
  RunProfilerResult
} from '@/types/profiler';

export async function runProfiler(payload: RunProfilerPayload): Promise<RunProfilerResult> {
  const response = await apiClient.post<RunProfilerResult>('/profiler/run', payload, {
    timeout: 120000
  });
  return response.data;
}

export async function fetchProfilerRuns(): Promise<ProfilerRunSummary[]> {
  const response = await apiClient.get<ProfilerRunSummary[]>('/profiler/runs');
  return response.data;
}

export async function clearProfilerRuns(): Promise<void> {
  await apiClient.delete('/profiler/runs');
}

export async function deleteProfilerRun(runId: string): Promise<void> {
  await apiClient.delete(`/profiler/runs/${encodeURIComponent(runId)}`);
}

export async function fetchProfilerProfile(runId: string): Promise<ProfilerProfile> {
  const response = await apiClient.get<ProfilerProfile>(`/profiler/runs/${encodeURIComponent(runId)}`);
  return response.data;
}

export async function fetchProfilerSnapshot(runId: string, path: string): Promise<ProfilerSnapshot> {
  const response = await apiClient.get<ProfilerSnapshot>(
    `/profiler/runs/${encodeURIComponent(runId)}/snapshot`,
    { params: { path } }
  );
  return response.data;
}

export async function fetchProfilerArtifact(runId: string, artifact: ProfilerArtifactRef): Promise<string> {
  const response = await apiClient.get<string>(
    `/profiler/runs/${encodeURIComponent(runId)}/artifact`,
    {
      params: { path: artifact.path },
      responseType: 'text',
      transformResponse: [(data) => data]
    }
  );
  return response.data;
}

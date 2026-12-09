import type { Plugin } from 'vite';

import { parseExampleApiPath, readRequestBody, sendJson } from './http';
import { loadLesson, loadLessonCodeFenceHighlights, scanExamples } from './lessons';
import {
  deleteProfilerRuns,
  listProfilerRuns,
  loadProfilerArtifact,
  loadProfilerProfile,
  loadProfilerSnapshot,
  profilerPathFromRequest,
  runProfiler
} from './profiler';
import { highlightSource, runSource, saveUserCode } from './runner';
import { loadGitSourceSnippet } from './sourceSnippets';
import type { LessonFile } from './types';

export function cyApiPlugin(): Plugin {
  return {
    name: 'cy-dev-api',
    configureServer(server) {
      server.middlewares.use('/api/examples', async (request, response, next) => {
        const rawUrl = request.url ?? '';
        const path = rawUrl.split('?', 1)[0] ?? '';

        if (path && path !== '/') {
          const target = parseExampleApiPath(path);
          if (!target) {
            next();
            return;
          }

          try {
            if (target.highlights) {
              sendJson(response, 200, await loadLessonCodeFenceHighlights(target.exampleId));
            } else {
              sendJson(response, 200, await loadLesson(target.exampleId));
            }
          } catch (error) {
            sendJson(response, 404, { message: error instanceof Error ? error.message : '示例不存在' });
          }
          return;
        }

        try {
          sendJson(response, 200, await scanExamples());
        } catch (error) {
          sendJson(response, 500, { message: error instanceof Error ? error.message : '加载示例失败' });
        }
      });

      server.middlewares.use('/api/run', async (request, response) => {
        if (request.method !== 'POST') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          const body = await readRequestBody(request);
          sendJson(response, 200, await runSource(body));
        } catch (error) {
          sendJson(response, 500, { message: error instanceof Error ? error.message : '运行失败' });
        }
      });

      server.middlewares.use('/api/highlight', async (request, response) => {
        if (request.method !== 'POST') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          const body = await readRequestBody(request);
          const files = Array.isArray(body.files)
            ? body.files
                .map((file): LessonFile | null => {
                  const data = file && typeof file === 'object' ? file as Record<string, unknown> : {};
                  if (typeof data.path !== 'string') {
                    return null;
                  }
                  return {
                    path: data.path,
                    source: String(data.source ?? ''),
                    isEntry: Boolean(data.isEntry)
                  };
                })
                .filter((file): file is LessonFile => Boolean(file))
            : undefined;
          sendJson(response, 200, await highlightSource({
            source: String(body.source ?? ''),
            filename: String(body.filename ?? 'snippet.cy'),
            files
          }));
        } catch (error) {
          sendJson(response, 500, { message: error instanceof Error ? error.message : '高亮解析失败' });
        }
      });

      server.middlewares.use('/api/profiler', async (request, response) => {
        const path = profilerPathFromRequest(request);

        try {
          if (path === '/run') {
            if (request.method !== 'POST') {
              sendJson(response, 405, { message: 'Method not allowed' });
              return;
            }
            sendJson(response, 200, await runProfiler(await readRequestBody(request)));
            return;
          }

          if (path === '/runs') {
            if (request.method === 'GET') {
              sendJson(response, 200, await listProfilerRuns());
              return;
            }
            if (request.method === 'DELETE') {
              sendJson(response, 200, await deleteProfilerRuns());
              return;
            }
            {
              sendJson(response, 405, { message: 'Method not allowed' });
              return;
            }
          }

          const match = path.match(/^\/runs\/([^/]+)(?:\/(snapshot|artifact))?$/);
          if (!match) {
            sendJson(response, 404, { message: 'Profiler endpoint not found' });
            return;
          }

          if (request.method === 'DELETE' && !match[2]) {
            sendJson(response, 200, await deleteProfilerRuns(decodeURIComponent(match[1])));
            return;
          }

          if (request.method !== 'GET') {
            sendJson(response, 405, { message: 'Method not allowed' });
            return;
          }

          const runId = decodeURIComponent(match[1]);
          const target = match[2];
          if (!target) {
            sendJson(response, 200, await loadProfilerProfile(runId));
            return;
          }

          const url = new URL(request.url ?? '/', 'http://127.0.0.1');
          const requestedPath = url.searchParams.get('path') ?? '';
          if (target === 'snapshot') {
            sendJson(response, 200, await loadProfilerSnapshot(runId, requestedPath));
            return;
          }

          response.statusCode = 200;
          response.setHeader('Content-Type', 'text/plain; charset=utf-8');
          response.end(await loadProfilerArtifact(runId, requestedPath));
        } catch (error) {
          sendJson(response, 400, { message: error instanceof Error ? error.message : 'Profiler API 失败' });
        }
      });

      server.middlewares.use('/api/user-code/save', async (request, response) => {
        if (request.method !== 'POST') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          sendJson(response, 200, await saveUserCode(await readRequestBody(request)));
        } catch (error) {
          sendJson(response, 400, { message: error instanceof Error ? error.message : '保存失败' });
        }
      });

      server.middlewares.use('/api/source-snippet', async (request, response) => {
        if (request.method !== 'GET') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          sendJson(response, 200, await loadGitSourceSnippet(request.url ?? '/'));
        } catch (error) {
          sendJson(response, 400, {
            message: error instanceof Error ? error.message : '源码片段加载失败'
          });
        }
      });
    }
  };
}

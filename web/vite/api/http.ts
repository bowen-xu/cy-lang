// Vite middleware 共用的请求解析与 JSON 响应边界。

export function sendJson(response: import('node:http').ServerResponse, status: number, body: unknown): void {
  response.statusCode = status;
  response.setHeader('Content-Type', 'application/json; charset=utf-8');
  response.end(JSON.stringify(body));
}

export function parseExampleApiPath(path: string): { exampleId: string; highlights: boolean } | null {
  const normalized = path.replace(/^\/+|\/+$/g, '');
  if (!normalized) {
    return null;
  }

  const highlights = normalized.endsWith('/highlights');
  const encodedId = highlights ? normalized.slice(0, -'/highlights'.length) : normalized;
  if (!encodedId) {
    return null;
  }

  try {
    return {
      exampleId: decodeURIComponent(encodedId),
      highlights
    };
  } catch {
    return null;
  }
}

export async function readRequestBody(request: import('node:http').IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];

  for await (const chunk of request) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }

  const raw = Buffer.concat(chunks).toString('utf8');
  return raw ? JSON.parse(raw) as Record<string, unknown> : {};
}

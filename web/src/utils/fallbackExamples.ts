import type { LessonExample } from '@/types/learn';

interface LessonMeta {
  title?: string;
  summary?: string;
  section?: string;
  guideSection?: string;
  order?: number;
  concepts?: string[];
  lessons?: Record<string, Omit<LessonMeta, 'lessons'>>;
}

const sourceModules = import.meta.glob('../../examples/**/*.cy', {
  eager: true,
  query: '?raw',
  import: 'default'
}) as Record<string, string>;

const metaModules = import.meta.glob('../../examples/**/lesson.json', {
  eager: true,
  import: 'default'
}) as Record<string, LessonMeta>;

function titleFromFilename(filename: string): string {
  return filename
    .replace(/\.cy$/, '')
    .split(/[-_]/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function normalizePath(path: string): string {
  return path.replace('../../examples/', '');
}

function metaFor(path: string): LessonMeta {
  const dir = path.split('/').slice(0, -1).join('/');
  const filename = path.split('/').at(-1) ?? path;
  const modulePath = `../../examples/${dir}/lesson.json`;
  const dirMeta = metaModules[modulePath] ?? {};
  return dirMeta.lessons?.[filename] ?? dirMeta;
}

export function loadFallbackExamples(): LessonExample[] {
  return Object.entries(sourceModules)
    .map(([modulePath, source], index) => {
      const relativePath = normalizePath(modulePath);
      const filename = relativePath.split('/').at(-1) ?? relativePath;
      const meta = metaFor(relativePath);
      const directoryPath = relativePath.split('/').slice(0, -1).join('/');
      const directoryMeta = metaModules[`../../examples/${directoryPath}/lesson.json`] ?? {};
      const section = meta.section ?? directoryMeta.section ?? relativePath.split('/')[0] ?? 'Examples';

      return {
        id: relativePath.replace(/\.cy$/, ''),
        title: meta.title ?? titleFromFilename(filename),
        summary: meta.summary ?? '运行该示例，查看 Cy 编译器返回的标准输出、错误信息和退出码。',
        section,
        guideSection: meta.guideSection ?? meta.title ?? titleFromFilename(filename),
        order: meta.order ?? index + 100,
        path: relativePath,
        concepts: meta.concepts ?? ['编辑当前示例代码', '可随时还原为示例原始内容', '查看编译输出和进程退出码'],
        defaultSource: source.trimEnd()
      };
    })
    .sort((a, b) => a.order - b.order || a.path.localeCompare(b.path));
}

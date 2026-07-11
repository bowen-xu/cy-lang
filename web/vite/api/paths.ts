import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const apiRoot = dirname(fileURLToPath(import.meta.url));

// 所有开发期文件访问都从这组根目录派生，便于统一审计路径边界。
export const webRoot = resolve(apiRoot, '../..');
export const projectRoot = resolve(webRoot, '..');
export const examplesRoot = resolve(webRoot, 'examples');
export const userCodeRoot = resolve(webRoot, 'user-code');
export const profilerRoot = resolve(webRoot, '.profiler');
export const profilerTempRoot = resolve(webRoot, '.tmp-profiler');
export const profilerBuildRoot = resolve(webRoot, '.tmp-profiler-build');

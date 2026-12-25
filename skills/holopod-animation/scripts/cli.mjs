import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

export function readJson(path) {
  if (/^(?:[\\/]{2}|[a-z]+:\/\/)/i.test(path)) throw Error('需要本地文件');
  try {
    return JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''));
  } catch {
    throw Error('本地 JSON 文件无法读取或解析');
  }
}

export function runCli(url, usage, action) {
  if (!process.argv[1] || pathToFileURL(process.argv[1]).href !== url) return;
  const args = process.argv.slice(2);
  if (args.length === 1 && args[0] === '--help') {
    console.log(usage);
    return;
  }
  try {
    console.log(JSON.stringify(action(args), null, 2));
  } catch (error) {
    // Suppress assertion diffs and supplied values, which may contain private metadata.
    const firstLine = error.message.split('\n')[0];
    console.error(firstLine.includes('未知字段') ? '契约包含未知字段' : firstLine);
    process.exitCode = 1;
  }
}

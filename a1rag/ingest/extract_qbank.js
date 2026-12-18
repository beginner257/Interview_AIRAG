// 从题库 HTML 里抽出内嵌的题目数据与领域/难度名称映射。
//
// 两个题库都是单页应用：正文只有几百字，题目数据全在 <script> 里的 JS 变量中。
//   技术面试题库：var DOMAINS = {fe:{name:"前端开发"},...}；DATA.push({id,d,l,q,a})
//   大厂面试题库：const DOMAINS = [{id:"java",name:"Java 后端",...}]；QB.push({d,l,qs:[...]})
// 直接当 HTML 解析只能拿到「正在加载题库…」，所以用 Node 在 vm 沙箱里执行数据语句。
// 领域中文名也从页面变量里读，不在 Python 侧硬编码。
//
// 用法：node extract_qbank.js <html路径>   → stdout 输出 JSON
const fs = require('fs');
const vm = require('vm');

// 从 start 位置起做括号配对，返回闭合括号的下标；跳过字符串里的括号与转义引号
function matchBracket(src, start, open, close) {
  let depth = 0;
  let inStr = false;
  let esc = false;
  for (let i = start; i < src.length; i++) {
    const c = src[i];
    if (inStr) {
      if (esc) esc = false;
      else if (c === '\\') esc = true;
      else if (c === '"') inStr = false;
      continue;
    }
    if (c === '"') inStr = true;
    else if (c === open) depth++;
    else if (c === close) {
      depth--;
      if (depth === 0) return i;
    }
  }
  throw new Error(`括号未配对：${open}${close}`);
}

// 提取 xxx.push(...) 的完整语句
function extractCalls(src, name) {
  const calls = [];
  const re = new RegExp('\\b' + name + '\\.push\\(', 'g');
  let m;
  while ((m = re.exec(src)) !== null) {
    const open = m.index + m[0].length - 1;
    const end = matchBracket(src, open, '(', ')');
    calls.push(src.slice(m.index, end + 1) + ';');
  }
  return calls;
}

// 提取 `var NAME = {` 或 `const NAME = [` 形式的声明
function extractDecl(src, name) {
  const re = new RegExp('(?:var|let|const)\\s+' + name + '\\s*=\\s*([\\[{])');
  const m = re.exec(src);
  if (!m) return null;
  const openIdx = m.index + m[0].length - 1;
  const isArr = src[openIdx] === '[';
  const end = matchBracket(src, openIdx, isArr ? '[' : '{', isArr ? ']' : '}');
  return src.slice(openIdx, end + 1);
}

function main() {
  const path = process.argv[2];
  if (!path) throw new Error('用法：node extract_qbank.js <html路径>');

  const html = fs.readFileSync(path, 'utf8');
  const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map((x) => x[1]);
  if (!scripts.length) throw new Error('未找到 <script> 块');
  // 数据语句与 DOMAINS/LEVELS 声明可能分散在不同 <script> 块里，
  // 所以逐块搜索，而不是只看最大的那一块。
  const out = {};

  for (const src of scripts) {
    for (const name of ['DATA', 'QB']) {
      const calls = extractCalls(src, name);
      if (!calls.length) continue;
      const ctx = {};
      vm.createContext(ctx);
      vm.runInContext(`const ${name} = [];\n${calls.join('\n')}\nthis.__out = ${name};`, ctx);
      out[name] = (out[name] || []).concat(ctx.__out);
    }

    // 领域名：数组形式 [{id,name}] 或对象形式 {key:{name}}
    if (!out.domains) {
      const domDecl = extractDecl(src, 'DOMAINS');
      if (domDecl) {
        const ctx = {};
        vm.createContext(ctx);
        vm.runInContext(`this.__out = ${domDecl};`, ctx);
        const dom = ctx.__out;
        const mapped = Array.isArray(dom)
          ? Object.fromEntries(dom.map((d) => [d.id, d.name]))
          : Object.fromEntries(Object.entries(dom).map(([k, v]) => [k, v.name]));
        if (Object.keys(mapped).length) out.domains = mapped;
      }
    }

    // 难度名：[{key,name}]（技术题库）或 [{k,n}]（大厂题库）
    if (!out.levels) {
      const lvlDecl = extractDecl(src, 'LEVELS');
      if (lvlDecl) {
        const ctx = {};
        vm.createContext(ctx);
        vm.runInContext(`this.__out = ${lvlDecl};`, ctx);
        const mapped = Object.fromEntries(
          ctx.__out.map((l) => [l.key || l.k, l.name || l.n]).filter(([k, v]) => k && v)
        );
        if (Object.keys(mapped).length) out.levels = mapped;
      }
    }
  }

  if (!out.DATA && !out.QB) throw new Error('未找到 DATA 或 QB 数据');
  process.stdout.write(JSON.stringify(out));
}

main();

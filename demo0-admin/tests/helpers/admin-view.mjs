import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { compileScript, parse } from 'vue/compiler-sfc'

/** 编译真实页面 setup，替换 UI 与 HTTP 边界；测试无需挂载浏览器或写业务数据。 */
export async function loadAdminView(relativePath, control = {}) {
  const root = fileURLToPath(new URL('../../', import.meta.url))
  const filename = path.join(root, 'src/views', relativePath)
  const { descriptor } = parse(readFileSync(filename, 'utf8'), { filename })
  let code = compileScript(descriptor, { id: relativePath }).content
  const key = `${relativePath}:${Math.random()}`
  globalThis.__adminViewControls ??= {}
  globalThis.__adminViewControls[key] = control
  const vueUrl = import.meta.resolve('vue')
  const bindings = [...code.matchAll(/import\s*\{([^}]+)\}\s*from\s*['"]([^'"]+)['"]/g)]
    .filter(([, , spec]) => spec !== 'vue' && !spec.includes('/utils/'))
    .flatMap(([, names]) => names.split(',').map(name => name.trim()).filter(Boolean))
  const stubSource = `
    export * from ${JSON.stringify(vueUrl)};
    const c = globalThis.__adminViewControls[${JSON.stringify(key)}];
    const Stub = { setup: () => () => null };
    export const onMounted = () => {}, onUnmounted = () => {}, onBeforeUnmount = () => {};
    export default Stub;
    ${[...new Set(bindings)].map(name => `export const ${name} = c[${JSON.stringify(name)}] ?? ${name === 'usePermission' ? "(() => ({hasAuthority:()=>true,hasAnyAuthority:()=>true,userStore:{userId:'999'}}))" : name === 'ElMessage' ? '{error(){},warning(){},success(){},info(){}}' : name === 'ElMessageBox' ? '{confirm:async()=>{}}' : 'Stub'};`).join('\n')}
  `
  const stubUrl = `data:text/javascript;base64,${Buffer.from(stubSource).toString('base64')}`
  code = code.replace(/from\s*['"]([^'"]+)['"]/g, (_, spec) => {
    if (spec === 'vue' || !spec.includes('/utils/')) return `from ${JSON.stringify(stubUrl)}`
    const resolved = path.resolve(path.dirname(filename), spec)
    return `from ${JSON.stringify(pathToFileURL(path.extname(resolved) ? resolved : `${resolved}.js`).href)}`
  })
  try {
    const module = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)
    return module.default.setup({}, { expose() {} })
  } finally {
    delete globalThis.__adminViewControls[key]
  }
}

export function deferred() {
  let resolve, reject
  const promise = new Promise((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

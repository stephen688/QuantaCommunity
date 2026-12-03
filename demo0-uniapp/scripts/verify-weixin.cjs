const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const dist = path.join(root, 'dist/build/mp-weixin');
const read = (file) => fs.readFileSync(file, 'utf8');
const json = (file) => JSON.parse(read(file));
const source = json(path.join(root, 'src/pages.json'));
const compiled = json(path.join(dist, 'app.json'));
const manifest = json(path.join(root, 'src/manifest.json'))['mp-weixin'];
const project = json(path.join(dist, 'project.config.json'));
const sourcePages = source.pages.map((page) => page.path);
const tabs = (config) => config.tabBar.list.map((item) => item.pagePath);

assert.deepEqual(compiled.pages, sourcePages, 'WeChat route order differs from pages.json');
assert.deepEqual(tabs(compiled), tabs(source), 'WeChat tab order differs from pages.json');
assert.equal(compiled.entryPagePath || compiled.pages[0], sourcePages[0], 'WeChat entry page differs from pages.json');
assert.equal(compiled.tabBar.custom, true, 'The custom tab bar is missing');
assert.equal(project.appid, manifest.appid, 'The build and source use different AppIDs');
assert.equal(project.libVersion ?? '', manifest.libVersion ?? '', 'The build uses a different default WeChat library');
assert.equal(compiled.style, manifest.style, 'The build uses a different native component style');
assert.equal(compiled.sitemapLocation, manifest.sitemapLocation, 'The build uses a different sitemap path');
if (compiled.sitemapLocation) json(path.join(dist, compiled.sitemapLocation));

if (process.argv[2]) {
  const legacyPath = path.resolve(process.argv[2]);
  const legacy = json(legacyPath);
  assert.deepEqual(sourcePages, legacy.pages, 'Page paths or order differ from the original program');
  assert.deepEqual(tabs(source), tabs(legacy), 'The tab order differs from the original program');
  assert.equal(compiled.style, legacy.style, 'The native component style differs from the original program');
  assert.equal(compiled.sitemapLocation, legacy.sitemapLocation, 'The sitemap path differs from the original program');
  if (legacy.sitemapLocation) {
    const legacySitemap = json(path.resolve(path.dirname(legacyPath), legacy.sitemapLocation));
    assert.deepEqual(json(path.join(dist, compiled.sitemapLocation)), legacySitemap,
      'The sitemap differs from the original program');
  }
}

const missing = new Set();
function checkFile(local, reference) {
  if (!fs.existsSync(local)) missing.add(reference);
}
function resolveReference(file, reference) {
  return reference.startsWith('/')
    ? path.join(dist, reference.slice(1))
    : path.resolve(path.dirname(file), reference);
}

for (const route of sourcePages) {
  for (const suffix of ['js', 'json', 'wxml', 'wxss']) {
    const file = `${route}.${suffix}`;
    checkFile(path.join(dist, file), file);
  }
}
for (const item of compiled.tabBar.list) {
  for (const icon of [item.iconPath, item.selectedIconPath]) {
    if (icon) checkFile(path.join(dist, icon), icon);
  }
}

let bytes = 0;
let wxssImports = 0;
for (const entry of fs.readdirSync(dist, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile()) continue;
  const file = path.join(entry.parentPath, entry.name);
  const relative = path.relative(dist, file);
  bytes += fs.statSync(file).size;

  if (entry.name.endsWith('.json')) {
    for (const component of Object.values(json(file).usingComponents || {})) {
      if (!component.startsWith('plugin://')) {
        checkFile(resolveReference(file, component) + '.json', `${relative} → ${component}.json`);
      }
    }
  }
  if (entry.name.endsWith('.wxss')) {
    for (const [, imported] of read(file).matchAll(/@import\s+(?:url\(\s*)?["']([^"']+)["']/g)) {
      if (/^(?:https?:)?\/\//.test(imported)) continue;
      wxssImports += 1;
      checkFile(resolveReference(file, imported), `${relative} → ${imported}`);
    }
  }
  if (/\.(wxml|wxss|js)$/.test(entry.name)) {
    for (const [asset] of read(file).matchAll(/\/(?:static|custom-tab-bar)\/[\w./-]+\.(?:png|svg|jpe?g|webp|gif|woff2|ttf)\b/g)) {
      checkFile(resolveReference(file, asset), `${relative} → ${asset}`);
    }
  }
}
assert.deepEqual([...missing], [], 'Missing references in the WeChat package');
console.log(`${sourcePages.length} pages, ${tabs(compiled).length} tabs, ${wxssImports} WXSS imports, ${bytes} bytes on disk`);

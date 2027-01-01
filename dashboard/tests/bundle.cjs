// Inspect emitted JS source maps before removing development artifacts.
// A missing match does not prove absence, especially for compiled vendor code.
const fs = require('node:fs');
const path = require('node:path');
const names = new Set();
let maps = 0;
function inspect(map) {
  for (const file of map.sources || []) {
    const parts = file.split('node_modules/');
    if (parts.length > 1) {
      const tail = parts.at(-1).split('/');
      names.add(tail[0].startsWith('@') ? tail.slice(0, 2).join('/') : tail[0]);
    }
  }
  for (const section of map.sections || []) if (section.map) inspect(section.map);
}
for (const name of fs.readdirSync('dist', {recursive: true})) {
  const filename = path.join('dist', name);
  if (name.endsWith('.js.map')) {
    inspect(JSON.parse(fs.readFileSync(filename, 'utf8')));
    maps++;
  }
  if (name.endsWith('.map')) fs.unlinkSync(filename);
}
console.log('Inspected', maps, 'JS maps and found', names.size, 'package names');
console.log('Mapped packages:', [...names].sort().join(', '));
if (!names.size) console.warn('::warning::No package names mapped. Browser dependency coverage unknown.');

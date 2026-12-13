// Copy the PlayCanvas engine (minified ESM build) and the ESM scripts in use
// from node_modules to lib/, served as is (GitHub Pages, serve_web.py).
// Run by "npm install" (postinstall) or "npm run vendor".
import { copyFileSync, mkdirSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const pkg = join(root, 'node_modules', 'playcanvas');
const out = join(root, 'lib', 'playcanvas');

// Files to copy: path in the package -> path in lib/playcanvas.
const FILES = [
    ['build/playcanvas.min.mjs', 'playcanvas.min.mjs'],
    ['LICENSE', 'LICENSE'],
    ['scripts/esm/shadow-catcher.mjs', 'scripts/esm/shadow-catcher.mjs'],
    ['scripts/esm/xr/xr-session.mjs', 'scripts/esm/xr/xr-session.mjs']
];

const version = JSON.parse(readFileSync(join(pkg, 'package.json'), 'utf8')).version;
rmSync(out, { recursive: true, force: true });
for (const [src, dst] of FILES) {
    const target = join(out, dst);
    mkdirSync(dirname(target), { recursive: true });
    copyFileSync(join(pkg, src), target);
}
console.log(`playcanvas ${version} copié dans lib/playcanvas (${FILES.length} fichiers)`);

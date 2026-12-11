// Copie du moteur PlayCanvas (build ESM minifié) et des scripts ESM utilisés
// depuis node_modules vers lib/, servi tel quel (GitHub Pages, serve_web.py).
// Lancé par « npm install » (postinstall) ou « npm run vendor ».
import { copyFileSync, mkdirSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const pkg = join(root, 'node_modules', 'playcanvas');
const out = join(root, 'lib', 'playcanvas');

// Fichiers à recopier : chemin dans le paquet -> chemin dans lib/playcanvas.
const FILES = [
    ['build/playcanvas.min.mjs', 'playcanvas.min.mjs'],
    ['LICENSE', 'LICENSE'],
    ['scripts/esm/camera-controls.mjs', 'scripts/esm/camera-controls.mjs'],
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

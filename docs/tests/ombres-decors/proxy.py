import json, subprocess, sys, glob, time, pathlib
R = pathlib.Path(sys.argv[1]); out = pathlib.Path(sys.argv[2]); vox = float(sys.argv[3]); op = sys.argv[4]
for n in sys.argv[5:]:
    m = json.loads((R/f'assets/splats/{n}.align.json').read_text())['moteurs']; s = m['echelle']; p = m['position']; c = m['mannequin']['position']
    lo, hi = [c[0]-3.5, -0.3, c[2]-3.5], [c[0]+3.5, 2.4, c[2]+3.5]
    f = lambda w: [w[0]/s-p[0], w[1]/s-p[1], w[2]/s-p[2]]  # splat-transform frame: Rz 180° already applied
    a, b = f(lo), f(hi); box = [min(x, y) for x, y in zip(a, b)] + [max(x, y) for x, y in zip(a, b)]
    src = glob.glob(str(R/f'data/splats/*_{n}/meta.json'))[0]
    t = time.time()
    r = subprocess.run(['splat-transform', '-w', '--no-tty', src, '--filter-box='+','.join(f'{v:.4f}' for v in box), str(out/f'{n}.voxel.json'),
        '--voxel-size', f'{vox/s:.4f}', '--voxel-opacity', op, '--collision-mesh', 'smooth'], capture_output=True, text=True)
    print(n, 'box', [round(v, 2) for v in box], f'{time.time()-t:.1f}s', r.returncode); print('\n'.join(l for l in (r.stdout+r.stderr).splitlines() if 'maxDynamic' not in l)[-1500:])

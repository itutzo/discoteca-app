"""Una sola prova que ho comprova tot abans d'instal·lar (29/12/2026).

    python pc/proves/tot.py <carpeta del codi> [--dades] [--identificacio]

Passa, una darrere l'altra, totes les proves tancades (sense internet ni NAS: dades i fonts falses) i escriu una
línia per prova (OK / FALLA i els segons). Al final, «TOT CORRECTE» o la llista de les que fallen: si en falla
alguna, no s'instal·la. Amb --identificacio també passa prova_identificacio.py (necessita internet i les claus;
es compara sola amb la referència desada: «PAS ENRERE» = falla). Amb --dades (al PC), també prova_artistes,
prova_duplicats i prova_formata, que llegeixen les dades reals i el NAS sense canviar res. No toca `dades/` ni el NAS.
"""
import os, re, subprocess, sys, tempfile, time

TANCADES = ('fitxa_desada', 'reintents', 'falten_fonts', 'anys', 'any_artista', 'guionet', 'caratules', 'desa',
            'format_nas', 'substitueix', 'restes', 'bessones', 'carpetes_partides', 'arxius_noms', 'discs_carpeta',
            'nom_carpeta', 'estils')
AMB_DADES = ('artistes', 'duplicats', 'formata')     # necessiten les dades reals i el NAS del PC (només llegeixen)
DOLENT = re.compile(r'Traceback \(most recent call last\)|\bFALLA\b|\bANOMALIA\b|PAS ENRERE|\bERROR\b')


def passa(nom, args, limit=900):
    ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'prova_{nom}.py')
    if not os.path.isfile(ruta):
        return None, 0, 'no hi és'
    t = time.time()
    try:
        r = subprocess.run([sys.executable, ruta] + args, capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=limit, env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        text = (r.stdout or '') + (r.stderr or '')
        ok = r.returncode == 0 and not DOLENT.search(text)
    except subprocess.TimeoutExpired:
        ok, text = False, f'ha passat de {limit} s'
    linies = [l for l in text.splitlines() if l.strip()]
    motiu = '' if ok else ' | '.join([l.strip() for l in linies if DOLENT.search(l)][:3] or linies[-2:])
    return ok, time.time() - t, motiu


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if not args:
        print(__doc__)
        return 2
    codi = os.path.abspath(args[0])
    proves = [(n, [codi]) for n in TANCADES]
    if '--dades' in sys.argv:
        proves += [(n, [codi]) for n in AMB_DADES]
    if '--identificacio' in sys.argv:
        proves.append(('identificacio', [codi, os.path.join(tempfile.gettempdir(), 'prova_identificacio.json')]))
    fallen, t0 = [], time.time()
    for nom, a in proves:
        ok, seg, motiu = passa(nom, a)
        if ok is None:
            print(f'  --     prova_{nom}.py ({motiu})')
            continue
        print(f'  {"OK   " if ok else "FALLA"}  prova_{nom}.py  ({seg:.0f} s){"  " + motiu[:300] if motiu else ""}', flush=True)
        if not ok:
            fallen.append(nom)
    print(f'\n{"TOT CORRECTE" if not fallen else "NO S INSTAL·LA: fallen " + ", ".join(fallen)}  ({time.time() - t0:.0f} s)')
    return 1 if fallen else 0


if __name__ == '__main__':
    sys.exit(main())

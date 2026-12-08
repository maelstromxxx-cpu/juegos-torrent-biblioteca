"""Juegos Torrent - genera biblioteca.json con hashes compatibles con Git.

Ubicar en la raíz del repositorio, junto a imagenes/, capturas/ y sinopsis/.
Los archivos TXT se publican con saltos de línea LF (ver .gitattributes).
No modifica las imágenes, capturas ni sinopsis originales.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
CARPETAS = {
    'imagenes': {'.jpg', '.jpeg', '.png', '.webp'},
    'capturas': {'.jpg', '.jpeg', '.png', '.webp'},
    'sinopsis': {'.txt'},
    'datos': {'.txt'},
}
LIMITE_BYTES = 12_000_000


def bytes_publicados(archivo: Path) -> bytes:
    """Reproduce la normalización de fin de línea de Git para TXT."""
    datos = archivo.read_bytes()
    if archivo.suffix.lower() == '.txt':
        # Git con atributos `text eol=lf` elimina el CR de cada CRLF.
        # NO convierte CR aislados: en CRCRLF debe quedar CRLF.
        datos = datos.replace(b'\r\n', b'\n')
    return datos


def rutas_git() -> list[str]:
    candidatos = []
    git = shutil.which('git')
    if git:
        candidatos.append(git)
    local = os.environ.get('LOCALAPPDATA')
    if local:
        candidatos.extend(str(p) for p in sorted(
            (Path(local) / 'GitHubDesktop').glob('app-*/resources/app/git/cmd/git.exe'),
            reverse=True))
    for git in candidatos:
        try:
            raiz = subprocess.check_output([git, 'rev-parse', '--show-toplevel'], cwd=BASE,
                                           stderr=subprocess.PIPE, timeout=30).decode('utf-8').strip()
            if Path(raiz).resolve() != BASE.resolve():
                continue
            salida = subprocess.check_output([git, 'ls-files', '-z'], cwd=BASE,
                                              stderr=subprocess.PIPE, timeout=30)
            return salida.decode('utf-8').split('\0')
        except (OSError, subprocess.SubprocessError, UnicodeError):
            continue
    raise RuntimeError('No se pudo consultar Git en la raíz del repositorio. Comprueba GitHub Desktop o Git en PATH.')


def validar_rutas(registros: list[dict], indexadas: list[str]) -> bool:
    # Comparar también directorios: Git distingue sus mayúsculas.
    def prefijos(ruta):
        partes = ruta.split('/')
        return ('/'.join(partes[:i]) for i in range(1, len(partes) + 1))

    mapa = {}
    for ruta in indexadas:
        if ruta and ruta.split('/')[0].casefold() in CARPETAS:
            for prefijo in prefijos(ruta):
                mapa.setdefault(prefijo.casefold(), set()).add(prefijo)
    conflictos = set()
    locales = {}
    for registro in registros:
        for prefijo in prefijos(registro['path']):
            clave = prefijo.casefold()
            for otro in mapa.get(clave, set()) | locales.get(clave, set()):
                if otro != prefijo:
                    conflictos.add((prefijo, otro))
            locales.setdefault(clave, set()).add(prefijo)
    if conflictos:
        print('ERROR: diferencias de mayúsculas/minúsculas detectadas:')
        for local, otro in sorted(conflictos):
            print(f'  Local: {local}\n  Git u otra ruta local: {otro}')
        print('Corrige los nombres en Git (renombrado intermedio con git mv) y vuelve a ejecutar.')
        print('No se modificó biblioteca.json.')
        return False
    return True


def main() -> int:
    registros = []
    omitidos = 0
    for nombre, extensiones in CARPETAS.items():
        carpeta = BASE / nombre
        if not carpeta.is_dir():
            print(f'Aviso: no existe la carpeta {nombre}/')
            continue
        for archivo in sorted(carpeta.rglob('*')):
            if not archivo.is_file():
                continue
            if archivo.is_symlink() or archivo.suffix.lower() not in extensiones:
                omitidos += 1
                continue
            if any(parte.is_symlink() for parte in archivo.relative_to(BASE).parents if parte != Path('.')):
                omitidos += 1
                continue
            try:
                if archivo.suffix.lower() == '.txt' and b'\r\r\n' in archivo.read_bytes():
                    print(f'AVISO: saltos de línea CRCRLF detectados: {archivo.relative_to(BASE)}; se calculará el hash como Git.')
                datos = bytes_publicados(archivo)
            except OSError as error:
                print(f'No se pudo leer {archivo.relative_to(BASE)}: {error}')
                omitidos += 1
                continue
            if not datos:
                print(f'ADVERTENCIA: archivo vacío omitido: {archivo.relative_to(BASE)}')
                omitidos += 1
                continue
            if len(datos) > LIMITE_BYTES:
                print(f'Omitido por tamaño: {archivo.relative_to(BASE)}')
                omitidos += 1
                continue
            registros.append({
                'path': archivo.relative_to(BASE).as_posix(),
                'size': len(datos),
                'sha256': hashlib.sha256(datos).hexdigest(),
            })

    if not registros:
        print('ERROR: no encontré archivos válidos. No se modificó biblioteca.json.')
        return 1

    try:
        indexadas = rutas_git()
    except RuntimeError as error:
        print(f'ERROR: {error} No se modificó biblioteca.json.')
        return 1
    if not validar_rutas(registros, indexadas):
        return 1
    print('Validación de nombres Git: correcta.')

    destino = BASE / 'biblioteca.json'
    contenido = json.dumps({'schema': 1, 'files': registros}, ensure_ascii=False, indent=2) + '\n'
    if destino.exists() and destino.read_text(encoding='utf-8') == contenido:
        print(f'Biblioteca sin cambios: {len(registros)} archivos.')
    else:
        temporal = BASE / 'biblioteca.json.tmp'
        temporal.write_text(contenido, encoding='utf-8', newline='\n')
        temporal.replace(destino)
        print(f'Actualizado biblioteca.json: {len(registros)} archivos.')
    if omitidos:
        print(f'Archivos omitidos: {omitidos}.')
    print('Ahora abrí GitHub Desktop: Commit to main y Push origin.')
    return 0


if __name__ == '__main__':
    sys.exit(main())

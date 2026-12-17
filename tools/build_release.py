"""Build an immutable SDK wheel from a clean source tree, never build/lib."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    version = tomllib.loads((root/'pyproject.toml').read_text('utf-8'))['project']['version']
    inputs = {p.relative_to(root).as_posix(): p.read_bytes() for p in (root/'src').rglob('*')
              if p.is_file() and p.suffix in {'.py', '.pyi', '.proto'}
              and '__pycache__' not in p.parts and not any(part.endswith('.egg-info') for part in p.parts)}
    inputs.update({name: (root/name).read_bytes() for name in ('pyproject.toml', 'LICENSE')})
    with tempfile.TemporaryDirectory(prefix='pinecone-release-') as temporary:
        stage = Path(temporary)
        for name, data in inputs.items():
            path = stage/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        subprocess.run([sys.executable, '-m', 'build', '--wheel', '--outdir', str(stage/'wheel')],
                       cwd=stage, env={**os.environ, 'SOURCE_DATE_EPOCH': '1797379200'}, check=True,
                       stdout=sys.stderr)
        artifact, = (stage/'wheel').glob('*.whl')
        body = artifact.read_bytes()
        with zipfile.ZipFile(artifact) as archive:
            expected = {name.removeprefix('src/'): data for name, data in inputs.items() if name.startswith('src/')}
            for name, data in expected.items():
                if archive.read(name) != data:
                    raise ValueError('SDK source mismatch: '+name)
            actual = {name for name in archive.namelist() if name.endswith(('.py', '.pyi', '.proto'))}
            if actual != set(expected):
                raise ValueError('SDK wheel contains stale or missing source files')
        digest = hashlib.sha256(body).hexdigest()
        output = args.output/digest
        output.mkdir(parents=True, exist_ok=True)
        path = output/artifact.name
        if path.exists() and path.read_bytes() != body:
            raise ValueError('Immutable SDK wheel collision')
        if not path.exists():
            with path.open('xb') as stream:
                stream.write(body)
        manifest = {'name': 'pinecone-lacerta', 'version': version, 'sha256': digest,
                    'wheel': str(path), 'source_hashes': {n: hashlib.sha256(b).hexdigest() for n, b in inputs.items()}}
        metadata = output/'manifest.json'
        data = json.dumps(manifest, sort_keys=True, indent=2).encode()
        if metadata.exists() and metadata.read_bytes() != data:
            raise ValueError('Immutable SDK manifest collision')
        if not metadata.exists():
            with metadata.open('xb') as stream:
                stream.write(data)
        print(json.dumps({'version': version, 'sha256': digest, 'wheel': str(path), 'sources': len(inputs)}))


if __name__ == '__main__':
    main()

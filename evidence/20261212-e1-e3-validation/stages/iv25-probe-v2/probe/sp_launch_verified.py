"""Verify the job-local, read-only SentencePiece wheel tree before starting child processes."""
import hashlib,json,os,sys
from pathlib import Path
def verified_path():
    pin=json.loads(Path(__file__).with_name('sentencepiece-pin.json').read_bytes())
    cache=Path(os.environ['EPD_HF_CACHE'])
    package=cache/pin['package_dir']
    if package.is_symlink() or not package.resolve().is_relative_to(cache.resolve()) or not os.statvfs(package).f_flag & os.ST_RDONLY:
        raise ValueError('Read-only, non-aliased tokenizer dependency required')
    if hashlib.sha256((cache/pin['wheel']).read_bytes()).hexdigest()!=pin['sha256']:
        raise ValueError('Wheel digest')
    files={v['path']:v for v in pin['entries']}
    if {p.relative_to(package).as_posix() for p in package.rglob('*') if p.is_file()}!=set(files):raise ValueError('Wheel inventory')
    for name,row in files.items():
        p=package/name
        if not p.resolve().is_relative_to(package.resolve()) or p.is_symlink() or p.stat().st_size!=row['bytes'] or hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:
            raise ValueError('Tokenizer dependency file changed')
    return str(package)
def confirm():
    import sentencepiece as lib
    path=Path(verified_path())
    pin=json.loads(Path(__file__).with_name('sentencepiece-pin.json').read_bytes())
    if lib.__version__!=pin['version'] or not Path(lib.__file__).resolve().is_relative_to(path):raise ValueError('Tokenizer runtime mismatch')
    native=getattr(lib,'_sentencepiece')
    if not Path(native.__file__).resolve().is_relative_to(path):raise ValueError('Tokenizer native runtime mismatch')
    return {'version':lib.__version__,'source_wheel_sha256':pin['sha256'],'native_module_sha256':hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),'scope':'Job-local tokenizer dependency, native model and vocabulary unmodified'}


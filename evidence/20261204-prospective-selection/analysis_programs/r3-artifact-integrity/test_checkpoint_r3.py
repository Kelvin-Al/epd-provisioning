"""Synthetic source-bound tests. Windows uses an explicit openat model.

No real campaign outputs or remote/GPU operations are accessed. POSIX-only
kernel NOFOLLOW/fsync guarantees still require the root operator's Linux check.
"""
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tarfile
import tempfile
import types
import unittest

SCRIPT = Path(__file__).with_name('checkpoint-r3.sh')
PYTHON = SCRIPT.read_text(encoding='utf-8').split("python3 -B - <<'PY'\n", 1)[1].rsplit('\nPY', 1)[0]


class OpenatModel:
    """Real temporary regular files, modeled dirfds/NOFOLLOW on Windows."""
    O_DIRECTORY = 1 << 28
    O_NOFOLLOW = 1 << 29
    O_NONBLOCK = 1 << 27

    def __init__(self):
        self.dirs = {}
        self.next = 100000
        self.links = set()
        self.special = set()
        self.opens = []
        self.before_open = None

    def __getattr__(self, key):
        return getattr(os, key)

    def directory(self, path):
        self.next += 1
        self.dirs[self.next] = Path(path)
        return self.next

    def resolve(self, name, dir_fd):
        return self.dirs[dir_fd] / name if dir_fd is not None else Path(name)

    def open(self, name, flags, mode=0o777, *, dir_fd=None):
        path = self.resolve(name, dir_fd)
        self.opens.append((path, flags))
        if self.before_open:
            self.before_open(path)
        if path in self.links and flags & self.O_NOFOLLOW:
            raise OSError(errno.ELOOP, 'modeled no-follow rejection')
        if flags & self.O_DIRECTORY:
            if not path.is_dir():
                raise FileNotFoundError(str(path))
            return self.directory(path)
        return os.open(path, flags & ~(self.O_DIRECTORY | self.O_NOFOLLOW | self.O_NONBLOCK), mode)

    def close(self, fd):
        if fd in self.dirs:
            del self.dirs[fd]
        else:
            os.close(fd)

    def dup(self, fd):
        return self.directory(self.dirs[fd]) if fd in self.dirs else os.dup(fd)

    def stat(self, name, *, dir_fd=None, follow_symlinks=True):
        path = self.resolve(name, dir_fd)
        value = self.normalized(os.stat(path))
        if path in self.links or path in self.special:
            fields = {k: getattr(value, k) for k in ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')}
            fields['st_mode'] = stat.S_IFLNK if path in self.links else stat.S_IFIFO
            return types.SimpleNamespace(**fields)
        return value

    def fstat(self, fd):
        return self.normalized(os.stat(self.dirs[fd]) if fd in self.dirs else os.fstat(fd))

    @staticmethod
    def normalized(value):
        # Native Windows path-stat and handle-fstat can expose creation/change
        # times differently. This is an explicit POSIX model, not a kernel test.
        fields = {key: getattr(value, key) for key in ('st_dev', 'st_ino', 'st_mode', 'st_size', 'st_mtime_ns')}
        fields['st_ctime_ns'] = value.st_mtime_ns
        return types.SimpleNamespace(**fields)

    def listdir(self, fd):
        return os.listdir(self.dirs[fd])

    def mkdir(self, name, mode=0o777, *, dir_fd=None):
        return os.mkdir(self.resolve(name, dir_fd), mode)

    def fsync(self, fd):
        if fd not in self.dirs:
            os.fsync(fd)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a = types.ModuleType('checkpoint_synthetic')
        self.a.__dict__['__name__'] = 'checkpoint_synthetic'
        exec(compile(PYTHON, str(SCRIPT), 'exec'), self.a.__dict__)
        self.fs = OpenatModel()
        self.a.os = self.fs
        self.fd = self.fs.directory(self.root)
        self.addCleanup(lambda: self.fs.close(self.fd))
        for name in ('results', 'qualification', 'execution', 'prepared-v2/images', 'secondary-prepared/images', 'code/execution'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.put('results/status.json', {'phase': 'finished'})
        self.put('execution/container-finished.json', {'secondary_S2': {'status': 'NOT_RUN'}, 'postflight_audit_verdict': 'PASS'})
        self.put('code/execution/frozen-identities.json', {'code_manifest_sha256': 'fixture-code', 'secondary_S2_enabled': True})
        self.a.CODE_SHA = 'fixture-code'
        self.a.CONTROL_SHA = hashlib.sha256((self.root / 'code/execution/frozen-identities.json').read_bytes()).hexdigest()
        self.put('prepared-v2/prepared-manifest.json', {'fixture': 'original inputs'})
        self.put('secondary-prepared/prepared-manifest.json', {'fixture': 'secondary inputs'})
        self.put('code-identity.json', {})
        self.put('resume-approval.json', {})
        (self.root / 'prepared-v2/images/original.bin').write_bytes(b'original-image')
        (self.root / 'secondary-prepared/images/original.bin').write_bytes(b'original-image')

    def put(self, label, value):
        path = self.root / label
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding='utf-8')

    def capture(self):
        return self.a.capture(self.fd, 'attempts/r3')

    def test_regular_capture_excludes_images_and_stream_hash_matches(self):
        receipt = self.capture()
        archive = self.root / 'checkpoints/finished.tar.gz'
        self.assertTrue(receipt['complete'])
        self.assertEqual(receipt['sha256'], hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(receipt['bytes'], archive.stat().st_size)
        self.assertEqual(receipt['excluded_image_leaves'], 2)
        with tarfile.open(archive) as source:
            self.assertTrue(all(m.isfile() and not m.islnk() for m in source.getmembers()))
            self.assertFalse(any('/images/' in m.name for m in source.getmembers()))
            self.assertEqual(source.extractfile('results/status.json').read(), (self.root / 'results/status.json').read_bytes())
        self.assertTrue(all(flags & self.fs.O_NOFOLLOW for _, flags in self.fs.opens))

    def test_existing_archive_and_metadata_never_overwritten(self):
        self.capture()
        receipt = self.root / 'checkpoints/finished.json'
        archive = self.root / 'checkpoints/finished.tar.gz'
        before = (receipt.read_bytes(), archive.read_bytes())
        with self.assertRaises(FileExistsError):
            self.capture()
        self.assertEqual(before, (receipt.read_bytes(), archive.read_bytes()))

    def test_missing_closed_container_fails_before_archive(self):
        (self.root / 'execution/container-finished.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.capture()
        self.assertFalse((self.root / 'checkpoints/finished.tar.gz').exists())

    def test_secondary_still_running_without_failure_is_rejected(self):
        self.put('execution/container-finished.json', {'secondary_S2': {'status': 'running'}, 'execution_exception_category': None})
        with self.assertRaisesRegex(ValueError, 'terminal closure'):
            self.capture()

    def test_terminal_secondary_failure_retained_without_success_claim(self):
        self.put('execution/container-finished.json', {'secondary_S2': {'status': 'running'}, 'failed_phase': 'secondary-S2',
                 'execution_exception_category': 'TimeoutError', 'postflight_audit_verdict': 'INCONCLUSIVE'})
        receipt = self.capture()
        self.assertTrue(receipt['complete'])
        self.assertEqual(receipt['closure']['execution_exception_category'], 'TimeoutError')
        self.assertEqual(receipt['closure']['postflight_audit_verdict'], 'INCONCLUSIVE')

    def test_directory_and_leaf_symlinks_cannot_be_followed(self):
        for label in ('results', 'results/status.json', 'prepared-v2/images/original.bin'):
            with self.subTest(label=label):
                self.fs.links.add(self.root / label)
                with self.assertRaises((ValueError, OSError)):
                    if label == 'results':
                        self.a.open_directory(self.fd, ('results',))
                    elif label.endswith('status.json'):
                        self.a.read_json(self.fd, label)
                    else:
                        directory = self.a.open_directory(self.fd, ('prepared-v2',))
                        try:
                            with tarfile.open(fileobj=io.BytesIO(), mode='w') as archive:
                                self.a.add_tree(archive, directory, ('prepared-v2',), {'regular_members': 0, 'excluded_image_leaves': 0}, True)
                        finally:
                            self.fs.close(directory)
                self.fs.links.clear()

    def test_nonregular_source_rejected_and_partial_retained_false(self):
        path = self.root / 'qualification/pipe'
        path.write_bytes(b'fixture-not-a-real-pipe')
        self.fs.special.add(path)
        with self.assertRaisesRegex(ValueError, 'Nonregular'):
            self.capture()
        receipt = json.loads((self.root / 'checkpoints/finished.json').read_bytes())
        self.assertFalse(receipt['complete'])
        self.assertEqual(receipt['error_category'], 'ValueError')
        self.assertTrue((self.root / 'checkpoints/finished.tar.gz').is_file())
        old = (self.root / 'checkpoints/finished.json').read_bytes()
        with self.assertRaises(FileExistsError):
            self.capture()
        self.assertEqual(old, (self.root / 'checkpoints/finished.json').read_bytes())

    def test_missing_required_input_cannot_mark_complete(self):
        (self.root / 'secondary-prepared/images/original.bin').unlink()
        (self.root / 'secondary-prepared/images').rmdir()
        (self.root / 'secondary-prepared/prepared-manifest.json').unlink()
        (self.root / 'secondary-prepared').rmdir()
        with self.assertRaisesRegex(ValueError, 'Required'):
            self.capture()
        self.assertFalse(json.loads((self.root / 'checkpoints/finished.json').read_bytes())['complete'])

    def test_source_mutated_during_fd_copy_is_rejected(self):
        path = self.root / 'results/status.json'
        class MutatingArchive:
            def addfile(self, member, source):
                source.read()
                path.write_bytes(b'changed while copied')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.a.add_regular(MutatingArchive(), self.fd, ('results', 'status.json'), ('results', 'status.json'), {'regular_members': 0, 'excluded_image_leaves': 0})

    def test_source_replaced_by_symlink_between_lstat_and_open_is_rejected(self):
        path = self.root / 'results/status.json'
        def race(observed):
            if observed == path:
                self.fs.links.add(path)
        self.fs.before_open = race
        with self.assertRaises(OSError):
            self.a.open_regular(self.fd, ('results', 'status.json'))

    def test_stream_hash_uses_8MiB_blocks(self):
        payload = b'x' * (17 * 1024 * 1024)
        path = self.root / 'large.bin'
        path.write_bytes(payload)
        observed, size = self.a.hash_regular(self.fd, 'large.bin')
        self.assertEqual((observed, size), (hashlib.sha256(payload).hexdigest(), len(payload)))
        self.assertEqual(self.a.BLOCK, 8 * 1024 * 1024)
        self.assertIn('source.read(BLOCK)', PYTHON)
        self.assertNotIn('read_bytes()', PYTHON)

    def test_unsafe_labels_and_wrong_controls_fail_closed(self):
        for label in ('../escape', '/absolute', 'a//b', 'a/./b', 'C:/a', 'a\\b', ''):
            with self.assertRaises(ValueError):
                self.a.parts(label)
        self.a.CONTROL_SHA = '0' * 64
        with self.assertRaisesRegex(ValueError, 'controls'):
            self.capture()

    @unittest.skipUnless(os.name == 'posix' and hasattr(os, 'O_NOFOLLOW'), 'requires actual POSIX openat/NOFOLLOW')
    def test_native_POSIX_complete_capture_and_link_rejection(self):
        self.fs = os
        self.a.os = os
        self.fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        receipt = self.capture()
        self.assertTrue(receipt['complete'])
        target = self.root / 'alias'
        target.symlink_to(self.root / 'results', target_is_directory=True)
        with self.assertRaises(OSError):
            self.a.open_directory(self.fd, ('alias',))
        leaf = self.root / 'leaf-link'
        leaf.symlink_to(self.root / 'results/status.json')
        with self.assertRaises(ValueError):
            self.a.open_regular(self.fd, ('leaf-link',))

    @unittest.skipUnless(os.name == 'posix' and hasattr(os, 'O_NOFOLLOW'), 'requires actual POSIX FIFO/openat')
    def test_native_POSIX_FIFO_preserves_incomplete_archive(self):
        self.fs = os
        self.a.os = os
        self.fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        os.mkfifo(self.root / 'qualification/fifo')
        with self.assertRaisesRegex(ValueError, 'Nonregular'):
            self.capture()
        receipt = json.loads((self.root / 'checkpoints/finished.json').read_bytes())
        self.assertFalse(receipt['complete'])
        self.assertEqual(receipt['error_category'], 'ValueError')


if __name__ == '__main__':
    unittest.main()

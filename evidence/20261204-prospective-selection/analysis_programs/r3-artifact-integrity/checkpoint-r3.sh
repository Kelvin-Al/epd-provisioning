set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
python3 -B - <<'PY'
"""Closed-stage capture only. Source/data/measurements are never modified."""
import hashlib
import json
import os
from pathlib import Path
import stat
import tarfile
import time

BLOCK = 8 * 1024 * 1024
CONTROL_SHA = '1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836'
CODE_SHA = '0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'


def require(value, message):
    if not value:
        raise ValueError(message)


def parts(label):
    require(isinstance(label, str) and label and '\\' not in label and ':' not in label,
            'Unsafe source label')
    result = tuple(label.split('/'))
    require(all(p and p not in ('.', '..') for p in result), 'Unsafe source component')
    return result


def stable(before, after):
    keys = ('st_dev', 'st_ino', 'st_mode', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    return all(getattr(before, key) == getattr(after, key) for key in keys)


def open_directory(base_fd, components):
    descriptor = os.dup(base_fd)
    try:
        for name in components:
            require(parts(name) == (name,), 'Unsafe directory component')
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def open_regular(base_fd, components):
    require(components, 'Empty source path')
    directory = open_directory(base_fd, components[:-1])
    try:
        name = components[-1]
        require(parts(name) == (name,), 'Unsafe regular-file component')
        before = os.stat(name, dir_fd=directory, follow_symlinks=False)
        require(stat.S_ISREG(before.st_mode), 'Source leaf is not a regular file')
        # NONBLOCK prevents a replacement FIFO from blocking before fstat.
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            observed = os.fstat(descriptor)
            require(stat.S_ISREG(observed.st_mode) and stable(before, observed), 'Source changed while opening')
        except BaseException:
            os.close(descriptor)
            raise
        return descriptor, observed
    finally:
        os.close(directory)


def read_json(base_fd, label):
    descriptor, before = open_regular(base_fd, parts(label))
    with os.fdopen(descriptor, 'rb') as source:
        data = source.read(16 * 1024 * 1024 + 1)
        require(len(data) <= 16 * 1024 * 1024 and stable(before, os.fstat(source.fileno())), 'JSON source changed or too large')
    return json.loads(data)


def hash_regular(base_fd, label):
    descriptor, before = open_regular(base_fd, parts(label))
    digest = hashlib.sha256()
    with os.fdopen(descriptor, 'rb') as source:
        while True:
            block = source.read(BLOCK)
            if not block:
                break
            digest.update(block)
        require(stable(before, os.fstat(source.fileno())), 'Hash source changed')
    return digest.hexdigest(), before.st_size


def add_tree(archive, directory, prefix, counts, skip_images=False):
    before = os.fstat(directory)
    names = sorted(os.listdir(directory))
    for name in names:
        require(parts(name) == (name,), 'Unsafe tree component')
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        require(not stat.S_ISLNK(info.st_mode), 'Symlink source is forbidden')
        if stat.S_ISDIR(info.st_mode):
            child = open_directory(directory, (name,))
            try:
                require(stable(info, os.fstat(child)), 'Directory changed while opening')
                add_tree(archive, child, prefix + (name,), counts, skip_images)
            finally:
                os.close(child)
        else:
            require(stat.S_ISREG(info.st_mode), 'Nonregular source is forbidden')
            add_regular(archive, directory, (name,), prefix + (name,), counts,
                        excluded=skip_images and 'images' in prefix + (name,))
    require(names == sorted(os.listdir(directory)) and stable(before, os.fstat(directory)),
            'Source directory changed during capture')


def add_regular(archive, base_fd, source_parts, archive_parts, counts, excluded=False):
    descriptor, before = open_regular(base_fd, source_parts)
    with os.fdopen(descriptor, 'rb') as source:
        if excluded:
            counts['excluded_image_leaves'] += 1
        else:
            member = tarfile.TarInfo('/'.join(archive_parts))
            member.size = before.st_size
            member.mode = stat.S_IMODE(before.st_mode)
            member.mtime = before.st_mtime_ns // 1000000000
            archive.addfile(member, source)
            counts['regular_members'] += 1
        require(stable(before, os.fstat(source.fileno())), 'Source file changed during capture')


def write_identity(directory, name, document):
    descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
    with os.fdopen(descriptor, 'wb') as target:
        target.write((json.dumps(document, indent=2, allow_nan=False) + '\n').encode())
        target.flush()
        os.fsync(target.fileno())
    os.fsync(directory)


def capture(root_fd, parent_relative):
    control = read_json(root_fd, 'code/execution/frozen-identities.json')
    require(hash_regular(root_fd, 'code/execution/frozen-identities.json')[0] == CONTROL_SHA
            and control.get('code_manifest_sha256') == CODE_SHA, 'Frozen source controls differ')
    try:
        status = read_json(root_fd, 'results/status.json')
    except FileNotFoundError:
        status = {'phase': 'qualification_stopped'}
    stage = status['phase']
    require(stage in ('awaiting_all-methods_review', 'finished', 'stopped', 'qualification_stopped'), 'Scientific stage is not closed')
    closure = {'container_finished': False}
    if stage == 'awaiting_all-methods_review':
        ready = read_json(root_fd, status['freeze_ready_file'])
        require(hash_regular(root_fd, ready['artifact'])[0] == ready['artifact_sha256'], 'Ready artifact changed')
    else:
        ended = read_json(root_fd, 'execution/container-finished.json')
        secondary = ended.get('secondary_S2', {})
        require(secondary.get('status') in ('completed', 'NOT_RUN', 'NOT_CONFIGURED')
                or (secondary.get('status') == 'running' and ended.get('failed_phase') == 'secondary-S2'
                    and ended.get('execution_exception_category')), 'Secondary phase has no terminal closure proof')
        closure = {'container_finished': True, 'secondary_record_status': secondary.get('status'),
                   'execution_exception_category': ended.get('execution_exception_category'),
                   'postflight_audit_verdict': ended.get('postflight_audit_verdict')}
    try:
        os.mkdir('checkpoints', 0o700, dir_fd=root_fd)
    except FileExistsError:
        pass
    output_fd = open_directory(root_fd, ('checkpoints',))
    archive_name, metadata_name = stage + '.tar.gz', stage + '.json'
    counts = {'regular_members': 0, 'excluded_image_leaves': 0}
    identity = {'path': parent_relative + '/checkpoints/' + archive_name,
                'attempt_relative_root': parent_relative, 'stage': stage, 'complete': False,
                'snapshot_utc_epoch': time.time(), 'closure': closure, **counts}
    created = False
    try:
        try:
            os.stat(metadata_name, dir_fd=output_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError('Existing checkpoint metadata is immutable')
        descriptor = os.open(archive_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=output_fd)
        created = True
        with os.fdopen(descriptor, 'wb') as fileobj:
            with tarfile.open(fileobj=fileobj, mode='w:gz', compresslevel=1) as archive:
                present = {}
                for label in ('results', 'results-s2', 'qualification', 'execution', 'prepared-v2', 'secondary-prepared'):
                    try:
                        directory = open_directory(root_fd, (label,))
                    except FileNotFoundError:
                        require(label == 'results-s2' or (label == 'secondary-prepared' and not control.get('secondary_S2_enabled')),
                                'Required source directory missing: ' + label)
                        present[label] = False
                        continue
                    present[label] = True
                    try:
                        add_tree(archive, directory, (label,), counts, label in ('prepared-v2', 'secondary-prepared'))
                    finally:
                        os.close(directory)
                for label in ('code-identity.json', 'resume-approval.json'):
                    add_regular(archive, root_fd, (label,), (label,), counts)
            fileobj.flush()
            os.fsync(fileobj.fileno())
            archived_identity = os.fstat(fileobj.fileno())
        identity.update(complete=True, directories_present=present, **counts)
    except BaseException as error:
        if created:
            identity.update(complete=False, error_category=type(error).__name__, **counts)
        raise
    finally:
        try:
            if created:
                try:
                    value, size = hash_regular(output_fd, archive_name)
                    if identity.get('complete'):
                        require(stable(archived_identity, os.stat(archive_name, dir_fd=output_fd, follow_symlinks=False)),
                                'Owned archive identity changed')
                    identity.update(sha256=value, bytes=size)
                except BaseException as error:
                    identity.update(complete=False, identity_error_category=type(error).__name__)
                write_identity(output_fd, metadata_name, identity)
        finally:
            os.close(output_fd)
    require(identity['complete'], 'Capture receipt is incomplete')
    return identity


def main():
    require(all(hasattr(os, key) for key in ('O_DIRECTORY', 'O_NOFOLLOW', 'O_NONBLOCK')),
            'Capture requires POSIX no-follow directory descriptors')
    parent = Path(os.environ['EPD_CAMPAIGN_ROOT']).resolve(strict=True)
    parent_fd = os.open(str(parent), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        registry = read_json(parent_fd, 'execution/task-jobs.json')
        require(registry.get('active_attempt') == 'attempts/r3', 'Require explicit third-attempt capture')
        root_fd = open_directory(parent_fd, ('attempts', 'r3'))
        try:
            print(json.dumps(capture(root_fd, 'attempts/r3')))
        finally:
            os.close(root_fd)
    finally:
        os.close(parent_fd)


if __name__ == '__main__':
    main()
PY

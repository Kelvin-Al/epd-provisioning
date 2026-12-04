"""Closed-stage capture only. Source/data/measurements are never modified."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tarfile
import time

BLOCK = 8 * 1024 * 1024
CORE_CONTROL = '1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836'
CORE_MANIFEST = '0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'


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


PLAN = 'e7b5451ce1724d9b1f45fa686ff21d40a2fd260087f119f7c5b5d604f99420e3'
PREPARED = '8e46f4cce48763b224c749ab53c7ee37f5d066af90b1d2893dd64f6f9e2f9497'
CANDIDATE = '7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a'
ALL_METHODS = 'b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991'
CODE_FILES = ('code/aux-code-manifest.json', 'code/aux-frozen-identities.json', 'code/freeze-manifest.json', 'code/execution/frozen-identities.json')
DIRECTORIES = ('prepared-decoder-r4', 'results-decoder-r4', 'forecasts', 'qualification', 'execution')


def closed_stage(state, container, host, control_sha):
    require(container.get('kind') == 'independent_decoder_R4_container_closure' and container.get('source_control_sha256') == control_sha,
            'R4 source-bound container closure required')
    require(type(host.get('container_returncode')) is int and isinstance(host.get('stop_reason'), str), 'R4 host closure required')
    require(state.get('logical_block') == 4 and state.get('native_block') == 1 and type(state.get('finished_mono_ns')) is int,
            'Closed R4 Controller namespace/time required')
    if state.get('execution') == 'completed' and state.get('phase') == 'finished':return 'finished'
    require(state.get('execution') == 'failed', 'R4 Controller is not closed')
    return 'stopped'  # Transport label only; original failed-phase status remains unchanged.


def control_graph(control, aux_sha, approval_sha):
    require(control.get('kind') == 'decoder_r4_frozen_execution_control'
            and control.get('aux_manifest_sha256') == aux_sha and control.get('approval_sha256') == approval_sha
            and control.get('core_manifest_sha256') == CORE_MANIFEST and control.get('core_control_sha256') == CORE_CONTROL
            and control.get('plan_sha256') == PLAN and control.get('prepared_manifest_sha256') == PREPARED
            and control.get('candidate_sha256') == CANDIDATE and control.get('all_methods_sha256') == ALL_METHODS,
            'External R4/core control identities differ')


def capture(root_fd, aux_sha, control_sha, approval_sha):
    require(hash_regular(root_fd, 'code/aux-code-manifest.json')[0] == aux_sha
            and hash_regular(root_fd, 'code/aux-frozen-identities.json')[0] == control_sha
            and hash_regular(root_fd, 'r4-approval.json')[0] == approval_sha
            and hash_regular(root_fd, 'code/freeze-manifest.json')[0] == CORE_MANIFEST
            and hash_regular(root_fd, 'code/execution/frozen-identities.json')[0] == CORE_CONTROL
            and hash_regular(root_fd, 'forecasts/candidate-freeze.json')[0] == CANDIDATE
            and hash_regular(root_fd, 'forecasts/all-methods-freeze.json')[0] == ALL_METHODS
            and hash_regular(root_fd, 'prepared-decoder-r4/prepared-manifest.json')[0] == PREPARED,
            'Externally pinned capture source bytes differ')
    control_graph(read_json(root_fd, 'code/aux-frozen-identities.json'), aux_sha, approval_sha)
    state = read_json(root_fd, 'results-decoder-r4/status.json')
    container = read_json(root_fd, 'execution/container-finished.json'); host = read_json(root_fd, 'execution/host-finished.json')
    stage = closed_stage(state, container, host, control_sha)
    closure_labels = ('results-decoder-r4/status.json', 'execution/container-finished.json', 'execution/host-finished.json', *CODE_FILES, 'r4-approval.json', 'forecasts/candidate-freeze.json', 'forecasts/all-methods-freeze.json')
    closure_hashes = {label: hash_regular(root_fd, label)[0] for label in closure_labels}
    try:os.mkdir('checkpoints', 0o700, dir_fd=root_fd)
    except FileExistsError:pass
    output_fd = open_directory(root_fd, ('checkpoints',)); root_before = os.fstat(root_fd)
    archive_name, metadata_name = 'closed-r4.tar.gz', 'closed-r4.json'
    counts = {'regular_members': 0, 'excluded_image_leaves': 0}
    identity = {'kind': 'R4_closed_byte_capture', 'path': 'checkpoints/' + archive_name, 'stage': stage, 'complete': False,
                'complete_scope': 'Byte transport capture only; not complete scientific coverage or a scientific PASS',
                'aux_manifest_sha256': aux_sha, 'control_sha256': control_sha, 'approval_sha256': approval_sha,
                'snapshot_utc_epoch': time.time(), 'closure_sha256': closure_hashes, 'scientific_campaign_verdict': 'INCONCLUSIVE', **counts}
    created = False
    try:
        try:os.stat(metadata_name, dir_fd=output_fd, follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError('Existing R4 receipt is immutable')
        descriptor = os.open(archive_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=output_fd); created = True
        with os.fdopen(descriptor, 'wb') as target:
            with tarfile.open(fileobj=target, mode='w:gz', compresslevel=1) as archive:
                for label in DIRECTORIES:
                    directory = open_directory(root_fd, (label,))
                    try:add_tree(archive, directory, (label,), counts, label == 'prepared-decoder-r4')
                    finally:os.close(directory)
                for label in (*CODE_FILES, 'r4-approval.json'):
                    add_regular(archive, root_fd, parts(label), parts(label), counts)
            target.flush();os.fsync(target.fileno());archived_identity = os.fstat(target.fileno())
        require(all(hash_regular(root_fd, label)[0] == value for label,value in closure_hashes.items()), 'Closed metadata changed during capture')
        require(stable(root_before, os.fstat(root_fd)), 'Task root changed during capture')
        identity.update(complete=True, **counts)
    except BaseException as error:
        if created:identity.update(complete=False, error_category=type(error).__name__, **counts)
        raise
    finally:
        try:
            if created:
                try:
                    value,size=hash_regular(output_fd,archive_name)
                    if identity.get('complete'):require(stable(archived_identity,os.stat(archive_name,dir_fd=output_fd,follow_symlinks=False)), 'Owned archive changed')
                    identity.update(sha256=value,bytes=size)
                except BaseException as error:identity.update(complete=False,identity_error_category=type(error).__name__)
                write_identity(output_fd,metadata_name,identity)
        finally:os.close(output_fd)
    require(identity['complete'], 'R4 capture incomplete')
    return identity


def main(argv=None):
    parser=argparse.ArgumentParser(description='Closed R4 byte capture; no scheduler, auth or GPU calls.')
    parser.add_argument('--root',type=Path,required=True)
    for name in ('aux-manifest-sha256','control-sha256','approval-sha256'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args(argv)
    require(all(hasattr(os,key) for key in ('O_DIRECTORY','O_NOFOLLOW','O_NONBLOCK')), 'POSIX no-follow directory descriptors required')
    fd=os.open(str(args.root.absolute()),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:print(json.dumps(capture(fd,args.aux_manifest_sha256,args.control_sha256,args.approval_sha256)))
    finally:os.close(fd)


if __name__=='__main__':main()

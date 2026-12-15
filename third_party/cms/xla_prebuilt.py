#!/usr/bin/env python3
"""Prepare a TensorFlow source checkout to consume an installed xla-tf package.

Run once in a fresh unpacked source tree, after applying CMS source patches.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOAD = re.compile(r'\bload\([^)]*\)', re.S)


def redirect(match):
    text = match.group()
    # Intercept the rules_cc primitive, including aliases such as _cc_library.
    if not re.match(r'load\(\s*[\'"]@rules_cc//cc:(?:cc_library|defs)\.bzl[\'"]', text):
        return text
    entries = re.findall(r'(?:\w+\s*=\s*)?[\'"][^\'"\n]+[\'"]', text)
    replacements = [e for e in entries[1:] if re.search(r'[\'"]cc_library[\'"]$', e)]
    if not replacements:
        return text
    remaining = [e for e in entries[1:] if e not in replacements]
    result = []
    if remaining:
        result.append('load(' + ', '.join([entries[0], *remaining]) + ')')
    result.append('load("@org_tensorflow//third_party/cms:xla_prebuilt.bzl", ' + ', '.join(replacements) + ')')
    return '\n'.join(result)


def prepare(prefix, expected_commit):
    prefix = prefix.resolve()
    identity = prefix / 'share/xla-tf/tensorflow-source-commit.txt'
    if not identity.is_file():
        raise ValueError('Missing xla-tf source identity')
    if identity.read_text().strip() != expected_commit:
        raise ValueError('xla-tf source pin does not match TensorFlow')
    archives = {}
    repos = {'xla': ROOT / 'third_party/xla', 'tsl': ROOT / 'third_party/xla/third_party/tsl'}
    for repo, source in repos.items():
        # xla and tsl archives are installed in disjoint xla/ and tsl/ paths.
        for archive in sorted((prefix / 'lib' / repo).rglob('lib*.pic.*')):
            if archive.suffix not in ('.a', '.lo'):
                continue
            relative = archive.relative_to(prefix / 'lib')
            package = relative.parent.as_posix()
            name = archive.name[3:].split('.pic.')[0]
            key = repo + '//' + package + ':' + name
            if key in archives:
                raise ValueError('Duplicate archive: ' + key)
            # cc_import requires an .a extension even for alwayslink .lo files.
            dest = source / 'cms_xla_archives' / relative.with_suffix('.a')
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_symlink():
                if dest.resolve() != archive.resolve():
                    raise ValueError('Conflicting archive link: ' + str(dest))
            else:
                dest.symlink_to(archive)
            archives[key] = dest.relative_to(source).as_posix()
        paths = list(source.rglob('*.bzl')) + list(source.rglob('BUILD')) + list(source.rglob('BUILD.bazel'))
        for path in paths:
            if path.is_symlink():
                continue
            original = path.read_text()
            updated = LOAD.sub(redirect, original)
            if updated != original:
                path.write_text(updated)
        build = source / 'BUILD.bazel'
        if not build.exists():
            build = source / 'BUILD'
        declaration = 'exports_files(glob(["cms_xla_archives/**/*.a"]))'
        if declaration not in build.read_text():
            with build.open('a') as stream:
                stream.write('\n' + declaration + '\n')
    if not archives:
        raise ValueError('No PIC XLA archives found in ' + str(prefix))
    (ROOT / 'third_party/cms/xla_manifest.bzl').write_text('ARCHIVES = ' + json.dumps(archives, indent=2, sort_keys=True) + '\n')
    print('Configured', len(archives), 'prebuilt XLA/TSL libraries; source:', identity.read_text().strip())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prefix', type=Path)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args()
    prepare(args.prefix, args.source_commit)

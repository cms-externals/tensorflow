#!/usr/bin/env python3
"""Export and consume CMS LLVM archives while retaining LLVM's Bazel rules."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path


def overlay_files(repository):
    overlay = repository / "utils/bazel/llvm-project-overlay"
    return sorted(
        p.relative_to(overlay)
        for p in overlay.rglob("*")
        if p.is_file() and (p.suffix == ".bzl" or p.name == "BUILD.bazel")
        and p.parts[len(overlay.parts)] in ("llvm", "mlir")
    )


def fingerprint(repository, files):
    paths = [*files, Path("vars.bzl"), Path("llvm/targets.bzl")]
    return {
        str(p): hashlib.sha256((repository / p).read_bytes()).hexdigest()
        for p in paths
    }


def source_identity(workspace):
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [workspace, *sorted(workspace.parent.glob("*.patch"))]
    }


def export(prefix, repository, workspace):
    """Record the exact patched build definitions and available artifacts."""
    files = overlay_files(repository)
    metadata = {
        "schema": 1,
        "source": source_identity(workspace),
        "definitions": fingerprint(repository, files),
        "archives": {},
        "binaries": sorted(p.name for p in (prefix / "bin").iterdir() if p.is_file()),
    }
    for project in ("llvm", "mlir"):
        # Bazel names alwayslink archives .lo; cc_import requires .a suffixes.
        for archive in (prefix / "lib" / project).glob("lib*.lo"):
            destination = archive.with_suffix(".a")
            if destination.exists():
                raise ValueError(f"Archive name collision: {destination}")
            archive.rename(destination)
        metadata["archives"][project] = {}
        for archive in sorted((prefix / "lib" / project).iterdir()):
            if archive.suffix not in (".a", ".lo") or archive.stem.endswith(".pic"):
                continue
            pic = archive.with_name(archive.stem + ".pic" + archive.suffix)
            if not pic.is_file():
                raise ValueError(f"Missing PIC archive {pic}")
            metadata["archives"][project][archive.stem[3:]] = {
                "static": archive.name, "pic": pic.name,
            }
    destination = prefix / "share/llvm-tf"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    shutil.copyfile(repository / "LICENSE.TXT", destination / "LICENSE.TXT")


def replace_load(match):
    """Redirect only C++ rule symbols, retaining other symbols in the load."""
    text = match.group()
    if "@rules_cc//" not in text:
        return text
    symbols = re.findall(r'"([^"\n]+)"', text)
    replaced = [s for s in symbols[1:] if s in ("cc_library", "cc_binary")]
    if not replaced:
        return text
    remaining = [s for s in symbols[1:] if s not in replaced]
    loads = []
    if remaining:
        loads.append("load(" + ", ".join(json.dumps(s) for s in [symbols[0], *remaining]) + ")")
    loads.append('load("//:cms_prebuilt.bzl", ' + ", ".join(json.dumps(s) for s in replaced) + ")")
    return "\n".join(loads)


def configure(prefix, repository, rules, workspace):
    metadata = json.loads((prefix / "share/llvm-tf/manifest.json").read_text())
    if metadata["schema"] != 1:
        raise ValueError("Unsupported llvm-tf manifest schema")
    if metadata["source"] != source_identity(workspace):
        raise ValueError("llvm-tf LLVM revision or patches do not match this TensorFlow checkout")
    for name, expected in metadata["definitions"].items():
        actual = hashlib.sha256((repository / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"llvm-tf does not match this LLVM checkout: {name}")
    for name in metadata["definitions"]:
        if name in ("vars.bzl", "llvm/targets.bzl"):
            continue
        path = repository / name
        original = path.read_text()
        updated = re.sub(r"\bload\([^)]*\)", replace_load, original, flags=re.S)
        if updated != original:
            # Overlay files are symlinks. Never modify the llvm-raw checkout.
            path.unlink()
            path.write_text(updated)
    for name, source in (("cms_include", prefix / "include"), ("cms_bin", prefix / "bin")):
        (repository / name).symlink_to(source, target_is_directory=True)
    for project in ("llvm", "mlir"):
        (repository / project / "cms_lib").symlink_to(prefix / "lib" / project, target_is_directory=True)
        build = repository / project / "BUILD.bazel"
        original = build.read_text()
        if build.is_symlink():
            build.unlink()
        build.write_text(
            'load("@rules_cc//cc:defs.bzl", _cms_native_cc_library = "cc_library")\n'
            + original + '\n'
            '_cms_native_cc_library(name = "_cms_private_headers", '
            'hdrs = glob(["lib/**/*.h", "lib/**/*.def"]), '
            'features = ["-parse_headers", "-layering_check"], '
            'visibility = ["//visibility:public"])\n'
        )
    (repository / "cms_prebuilt.bzl").write_text(rules.read_text())
    (repository / "cms_manifest.bzl").write_text(
        "ARCHIVES = " + repr(metadata["archives"]) + "\n"
        "BINARIES = " + repr(metadata["binaries"]) + "\n"
    )
    build = repository / "BUILD.bazel"
    original = build.read_text() if build.exists() else ""
    if build.is_symlink():
        build.unlink()
    build.write_text(
        'load("@rules_cc//cc:defs.bzl", "cc_library")\n' + original + '\n'
        'cc_library(name = "cms_headers", hdrs = glob(["cms_include/**"]), '
        'includes = ["cms_include"], visibility = ["//visibility:public"])\n'
        'exports_files(glob(["cms_bin/*"]))\n'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("export", "configure"))
    parser.add_argument("prefix", type=Path)
    parser.add_argument("repository", type=Path)
    parser.add_argument("rules", nargs="?", type=Path)
    parser.add_argument("--llvm-workspace", type=Path,
                        default=Path("third_party/xla/third_party/llvm/workspace.bzl"))
    args = parser.parse_args()
    if args.mode == "export":
        export(args.prefix, args.repository, args.llvm_workspace)
    else:
        configure(args.prefix, args.repository, args.rules or Path(__file__).with_suffix(".bzl"), args.llvm_workspace)


if __name__ == "__main__":
    main()

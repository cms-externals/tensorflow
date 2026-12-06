"""Use llvm-tf artifacts for LLVM rules, preserving downstream source builds."""

load("@rules_cc//cc:cc_binary.bzl", _cc_binary = "cc_binary")
load("@rules_cc//cc:cc_import.bzl", "cc_import")
load("@rules_cc//cc:cc_library.bzl", _cc_library = "cc_library")
load("@rules_cc//cc:defs.bzl", "CcInfo")
load("//:cms_manifest.bzl", "ARCHIVES", "BINARIES")

_REPOSITORY = Label("//:cms_prebuilt.bzl").workspace_name

def _is_prebuilt_package():
    return native.repository_name().lstrip("@") == _REPOSITORY and native.package_name() in ARCHIVES

def _verify_headers_only_impl(ctx):
    sources = [f.short_path for f in ctx.files.srcs if f.extension in ["c", "cc", "cpp", "cxx", "s", "S", "o", "a"]]
    if sources:
        fail("llvm-tf is missing archive for " + ctx.attr.library + ": " + str(sources[:3]))
    return [CcInfo()]

_verify_headers_only = rule(
    implementation = _verify_headers_only_impl,
    attrs = {
        "srcs": attr.label_list(allow_files = True),
        "library": attr.string(),
    },
)

def cc_library(name, **kwargs):
    if not _is_prebuilt_package():
        _cc_library(name = name, **kwargs)
        return
    project = native.package_name()
    archives = ARCHIVES[project]
    deps = kwargs.get("deps", []) + ["//:cms_headers", ":_cms_private_headers"]
    if name in archives:
        archive = archives[name]
        imported = "_cms_archive_" + name
        cc_import(
            name = imported,
            static_library = "cms_lib/" + archive["static"],
            pic_static_library = "cms_lib/" + archive["pic"],
            alwayslink = kwargs.get("alwayslink", False),
            testonly = kwargs.get("testonly", False),
        )
        deps += [":" + imported]
    elif kwargs.get("srcs", []):
        checked = "_cms_headers_only_" + name
        _verify_headers_only(
            name = checked,
            library = "//" + project + ":" + name,
            srcs = kwargs["srcs"],
            testonly = kwargs.get("testonly", False),
        )
        deps += [":" + checked]
    # Generated headers are already installed. Keep compilation definitions and
    # link dependencies, but do not pull LLVM's source/header generation actions.
    attrs = {
        key: value
        for key, value in kwargs.items()
        if key in [
            "implementation_deps", "defines", "linkopts", "linkstatic",
            "visibility", "testonly", "tags", "target_compatible_with",
            "compatible_with", "restricted_to", "features", "licenses",
        ]
    }
    # Keep target-specific search paths for generated target-private headers.
    includes = [
        "../cms_include" if path == "include" else "../cms_include/" + project + "/" + path
        for path in kwargs.get("includes", [])
    ]
    _cc_library(name = name, deps = deps, includes = includes, **attrs)

def _binary_impl(ctx):
    if not ctx.file.binary:
        fail("llvm-tf does not provide tool " + ctx.label.name)
    output = ctx.actions.declare_file(ctx.label.name)
    ctx.actions.symlink(output = output, target_file = ctx.file.binary, is_executable = True)
    return [DefaultInfo(executable = output, runfiles = ctx.runfiles(files = [output]))]

_prebuilt_binary = rule(
    implementation = _binary_impl,
    attrs = {"binary": attr.label(allow_single_file = True)},
    executable = True,
)

def cc_binary(name, **kwargs):
    if not _is_prebuilt_package():
        _cc_binary(name = name, **kwargs)
        return
    attrs = {
        key: value
        for key, value in kwargs.items()
        if key in ["visibility", "testonly", "tags", "target_compatible_with"]
    }
    _prebuilt_binary(
        name = name,
        binary = "//:cms_bin/" + name if name in BINARIES else None,
        **attrs
    )

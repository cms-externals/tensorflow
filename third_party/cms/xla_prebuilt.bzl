"""Import packaged XLA/TSL C++ libraries while preserving their dependencies."""
load("@rules_cc//cc:cc_library.bzl", _cc_library = "cc_library")
load("@rules_cc//cc:cc_import.bzl", "cc_import")
load("@rules_cc//cc:defs.bzl", "CcInfo")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@org_tensorflow//third_party/cms:xla_manifest.bzl", "ARCHIVES")

def _check_impl(ctx):
    compiled = [f.short_path for f in ctx.files.srcs if f.extension in ["cc", "cpp", "c", "cxx", "S", "s", "o", "a", "lo"]]
    if compiled:
        fail("xla-tf is missing archive for " + ctx.attr.library + ": " + str(compiled[:3]))
    return [CcInfo()]

_check_headers = rule(
    implementation = _check_impl,
    attrs = {"srcs": attr.label_list(allow_files = True), "library": attr.string()},
)

def _source_headers_impl(ctx):
    headers = [f for f in ctx.files.srcs if f.extension in ["h", "hh", "hpp", "hxx", "inc", "inl", "def", "cuh"]]
    return [CcInfo(compilation_context = cc_common.create_compilation_context(headers = depset(headers)))]

_source_headers = rule(
    implementation = _source_headers_impl,
    attrs = {"srcs": attr.label_list(allow_files = True)},
)

def cc_library(name, **kwargs):
    repository = native.repository_name().lstrip("@")
    if repository not in ["xla", "tsl"]:
        _cc_library(name = name, **kwargs)
        return
    package = native.package_name()
    # cc_ir_header extracts individual LLVM bitcode objects from CcInfo.
    # cc_import only exposes archives, so retain these small IR compilation
    # targets for the header/object generator in the consumer build.
    if package == "xla/codegen/intrinsic/cpp" and name in [
        "tanh_ll_lib", "eigen_unary_32_ll_lib", "eigen_unary_64_ll_lib",
    ]:
        _cc_library(name = name, **kwargs)
        return
    key = repository + "//" + package + ":" + name
    archive = ARCHIVES.get(key)
    deps = kwargs.pop("deps", [])
    if archive:
        imported = "_cms_xla_archive_" + name
        cc_import(
            name = imported,
            static_library = "@" + repository + "//:" + archive,
            pic_static_library = "@" + repository + "//:" + archive,
            alwayslink = kwargs.get("alwayslink", False),
            testonly = kwargs.get("testonly", False),
        )
        deps = deps + [":" + imported]
        # Native cc_library also declares headers carried in srcs. Preserve
        # those inputs when replacing its compiled sources with an archive.
        headers = "_cms_xla_source_headers_" + name
        _source_headers(
            name = headers,
            srcs = kwargs.pop("srcs", []),
            testonly = kwargs.get("testonly", False),
        )
        deps = deps + [":" + headers]
    elif kwargs.get("srcs", []):
        checked = "_cms_xla_headers_" + name
        _check_headers(
            name = checked,
            srcs = kwargs["srcs"],
            library = key,
            testonly = kwargs.get("testonly", False),
        )
        deps = deps + [":" + checked]
        # The check rejects compiled sources; keep header sources available.
    _cc_library(name = name, deps = deps, **kwargs)

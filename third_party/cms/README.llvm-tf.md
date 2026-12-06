# Prebuilt LLVM/MLIR for CMS

`LLVM_TF_ROOT` selects the LLVM and MLIR archives and tools produced by the
cmsdist `llvm-tf` recipe. Without this variable, TensorFlow uses its normal
LLVM source build.

The recipe builds `@llvm-project//llvm:all` and `@llvm-project//mlir:all` from
TensorFlow's pinned and patched LLVM checkout. It installs public and generated
headers, target-private headers used by XLA, static and PIC archives in separate `lib/llvm` and `lib/mlir`
directories, and the compiled tools. The export command records the LLVM source
pin, patch checksums, configured build definitions and available artifacts in
`share/llvm-tf/manifest.json`.

When the variable is set, LLVM repository configuration verifies that manifest
and redirects LLVM/MLIR C++ rules to the installed archives and executables.
The original Bazel labels, dependencies, public defines, TableGen inputs and
Starlark helpers remain available. TensorFlow, XLA and other repositories still
compile their own code and generate their own TableGen outputs. A requested
compiled library without a packaged archive fails during analysis.

Keep the compiler, C++ ABI, build mode and architecture flags compatible between
the producer and consumer. cmsdist selects `llvm-tf_x86-64-v2` for the matching
TensorFlow variant. Keep the producer source pin independent of TensorFlow-only
updates, and update it when LLVM's revision, patches or build configuration
change.

For an already configured TensorFlow checkout, verify that the wheel has no
LLVM/MLIR compilation actions with the usual CMS Bazel build options:

```sh
export LLVM_TF_ROOT=/path/to/installed/llvm-tf
bazel aquery 'mnemonic("CppCompile", filter("@.*llvm-project//(llvm|mlir):", deps(//tensorflow/tools/pip_package:wheel)))'
```

An empty action result confirms that the LLVM/MLIR library sources are not
compiled. LLVM sources are still fetched to provide the original Bazel rules
and TableGen definitions. This check does not replace building and testing the
complete TensorFlow wheel.

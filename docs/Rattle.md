# Rattle integration · Rattle への組み込み

[English](#english) · [日本語](#日本語) · [API](API.md) · [日本語 API](API.ja.md)

## English

Use the [Bazel library](../BUILD.bazel) for a native Rattle application. To share a module with a Solana program, copy [rattle_float.rt](../rattle_float.rt). Both interfaces use the same integer arithmetic and the same 11 formats. Rattle Float is an independent package.

### Native toolchain

The upstream [Rattle research preview](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) targets x86-64 Linux with AVX2. Use Bazelisk as `bazel` or install Bazel 9.3.1. For a source build, upstream recommends 32 GiB of memory. Allow several hours. See its [build instructions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source) for the prerequisites.

Run the [setup commands](#setup) once if you need the native compiler. The Solana build only needs [rattlec](https://github.com/RattleSolana/rattlec) 0.4.0.

### Using the library

- **Native dependency** — use [the external project example](#dependency). The crate depends only on Rattle's `core`. Its root uses ordinary Rattle, so a function can call it without permission to print or perform other IO. To use the built-in `f64` alongside the software format, alias the module with `use rattle_float::f64 as binary64;`. Exchange the bits with `value.to_bits()` and `f64::from_bits(bits)`.
- **Portable module** — follow [the two-file example](#portable). In a native project include `rattle_float.rt` in your rule's `srcs`, or put it next to `src/main.rt` in a package using the default glob. On Solana, put it next to the file that declares the module. The same module works in either program. Choose the crate import or the copied module for each program.
- **Separate modules** — existing Solana projects can keep `mod float;` for binary, `mod decimal;` for decimal and `mod radix;` for conversions between the two. The portable module already contains all three.

To compare both targets, install the [Solana test dependencies](../README.md#verify) and run `./verify.sh --native` with `RATTLE_HOME` set to the directory that contains `build/rattle`. The [verification guide](verification.md) explains coverage and limits.

## 日本語

本家 Rattle のアプリからは [Bazel ライブラリ](../BUILD.bazel)として使えます。Solana とコードを共有する場合は、[rattle_float.rt](../rattle_float.rt) をコピーします。どちらも同じ整数演算で11形式を扱えます。Rattle Float は独立した外部パッケージです。

### 本家の開発環境

本家の [Rattle 研究プレビュー版](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) は AVX2 対応の x86-64 Linux 向けです。Bazelisk を `bazel` として使うか、Bazel 9.3.1 を用意してください。コンパイラをソースから作る場合、本家の推奨メモリは 32 GiB で、ビルドに数時間かかります。依存ツールは[本家の手順](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source)を参照してください。

本家のコンパイラが未導入なら、[初回セットアップ](#setup)を実行します。Solana 向けのビルドだけなら [rattlec](https://github.com/RattleSolana/rattlec) 0.4.0 で実行できます。

### 組み込み方

- **本家のアプリ**では[外部プロジェクトの設定例](#dependency)を使います。ライブラリの依存先は本家の `core` だけです。クレートのルートは通常の Rattle で、入出力を許可していない関数からも演算を呼び出せます。本家の組み込み型 `f64` と併用する場合は `use rattle_float::f64 as binary64;` として別名を付けます。ビット列は `value.to_bits()` と `f64::from_bits(bits)` で受け渡せます。
- **本家と Solana で共有**するなら、[2ファイルの例](#portable)を使います。本家では `rattle_float.rt` をビルド対象の `srcs` に追加します。既定の設定なら `src/main.rt` と同じ場所に置くだけです。Solana でもモジュールを宣言するファイルの隣に置いてください。1つのプログラム内ではクレートとしての読み込みとファイルのコピーのどちらかを選びます。
- **既存の Solana プログラム**では、引き続き二進の `mod float;`、十進の `mod decimal;`、相互変換の `mod radix;` を使えます。1ファイル版にはこの3つが入っています。

両方の出力を照合するには、[Solana のテスト環境](../README.ja.md#手元で検証する)を用意し、`build/rattle` があるディレクトリを `RATTLE_HOME` に指定して `./verify.sh --native` を実行します。比較の対象と範囲は[検証資料](verification.md)にまとめています。

## Setup

```sh
# Start in the directory that will contain both checkouts.
git clone https://github.com/anthropics/rattle.git
git -C rattle checkout 3237c1496bb7566637d2bacf51c67d8c984d4e56
(cd rattle/antt && rustup target add x86_64-unknown-linux-musl)
(cd rattle/rattle && ./bootstrap.sh)

git clone https://github.com/mk-murayama/rattle-float.git
cd rattle-float
export RATTLE_HOME="$(cd ../rattle/rattle && pwd)"
bazel run --override_module=rattle="$RATTLE_HOME" //examples/native
```

`RATTLE_HOME` points to the inner `rattle/` folder. The default [MODULE.bazel](../MODULE.bazel) uses `../rattle/rattle`. The override allows any other location.

`RATTLE_HOME` は内側の `rattle/` ディレクトリです。[MODULE.bazel](../MODULE.bazel) の既定値は `../rattle/rattle` です。配置が異なる場合は `--override_module` で指定できます。

## Dependency

For sibling checkouts of `app/`, `rattle/` and `rattle-float/`, use these files in `app/`. If your project already defines `rattle`, keep its existing definition.

`app/`、`rattle/`、`rattle-float/` を同じ親ディレクトリに置いたときの `app/` の例です。`rattle` の設定がすでにあればそのまま使います。

**`MODULE.bazel`**

```python
module(name = "app")
bazel_dep(name = "rattle")
local_path_override(module_name = "rattle", path = "../rattle/rattle")
bazel_dep(name = "rattle_float")
local_path_override(module_name = "rattle_float", path = "../rattle-float")
```

**`BUILD.bazel`**

```python
load("@rattle//bazel:rules.bzl", "rattle_binary")

rattle_binary(
    name = "app",
    deps = [
        "@rattle_float//:rattle_float",
        "@rattle//library/std",
    ],
)
```

**`src/main.rt`**

```rust
use rattle_float::{d64, f64 as binary64, flags, radix, rounding};

fn amount() -> u64 {
    d64::add(d64::from_parts(false, 1, -1), d64::from_parts(false, 2, -1))
}

#[unconfined]
fn main() {
    let sum = amount();
    assert_eq!(sum, d64::from_parts(false, 3, -1));
    let (bits, status) = radix::d64_to_f64_round(sum, rounding::NEAREST_EVEN);
    assert_eq!(bits, binary64::from_ratio(3, 10));
    assert_eq!(status, flags::INEXACT);
    println!("{bits:#018x} {status}");
}
```

```sh
bazel run //:app
# 0x3fd3333333333333 1
```

### GitHub

To fetch Rattle Float directly, keep `bazel_dep(name = "rattle_float")` and replace just its `local_path_override` with the following rule. For reproducible builds, replace `branch = "main"` with `commit = "…"` using the full commit ID from a revision you tested.

GitHub から直接取得するには、`bazel_dep(name = "rattle_float")` を残し、`rattle_float` の `local_path_override` だけを次の設定に置き換えます。実運用でバージョンを固定するときは `branch = "main"` を `commit = "…"` に変更し、確認済みのコミット ID を省略せずに指定してください。

```python
git_override(
    module_name = "rattle_float",
    remote = "https://github.com/mk-murayama/rattle-float.git",
    branch = "main",
)
```

## Portable

Copy [rattle_float.rt](../rattle_float.rt) and [portable.rt](../portable.rt) together. The same program checks the exact decimal sum and its inexact binary conversion. Native Rattle starts at `main`. Solana starts at `entrypoint`. Both return zero on success.

[rattle_float.rt](../rattle_float.rt) と [portable.rt](../portable.rt) はそのまま両方で使えます。同じ計算で、十進の和が正確に表現できることと、二進変換で丸めが起こることを確認します。本家は `main`、Solana は `entrypoint` から開始し、成功時にはどちらも 0 を返します。

```rust
mod rattle_float;
use rattle_float::float::{f64, flags, rounding};
use rattle_float::decimal::d64;
use rattle_float::radix;
```

```sh
# From the rattle-float checkout
bazel run --override_module=rattle="$RATTLE_HOME" //:portable
rattlec build portable.rt --strict -o portable.so
```

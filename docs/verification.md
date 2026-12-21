# Verification and compute costs

[English overview](../README.md) · [日本語の使い方](../README.ja.md) · [API](API.md) · [日本語 API](API.ja.md)

## 検証の読み方

`./verify.sh` は配布ファイルの再生成、ホスト側の比較、Solana 版 Rattle のビルド、LiteSVM での検証を行います。`--exhaustive` では、8・16ビットの全符号化と FP8 の全入力ペアを VM で検証し、ホスト側で FP8 の全入力組と全丸めモードの積和演算を調べます。`--rust-sbf` を付けると、別途 Solana Rust でビルドしたプログラムも VM で実行します。

本家 Rattle と Solana 版 Rattle で、**4,674,054 件すべての結果と状態が一致**しました。内訳は二進演算・変換 2,477,407 件、十進演算・変換 1,446,987 件、二進と十進の相互変換など 743,610 件、Python も含めた全110方向の追加照合 6,050 件です。別途、Solana Rust 版も **657,242 件**のチェックに合格しました。

GCC、Berkeley SoftFloat、MPFR を使った大規模な比較はホスト側で別に実行しています。16ビットの四則演算の総当たりは下記の `--pairs` で再現できます。より広い形式の検証には境界値とサンプルを使っています。

二進と十進の間は48方向をテストしています。GCC 14.2.0 と比較した24方向・6億件のうち、`d128` への変換で2,382件の差がありました。すべて十進34桁に正確に収まる整数で、ゼロ方向に近づく丸めが指定されたときに GCC の係数が1小さくなる例です。元のビット列から整数演算だけで値と指数を復元すると全件で Rattle Float と一致しました。[再現用のプログラム](../tests/check_casts.py)も同梱しています。

CU 表は、入力の読み取りやログ出力も含む命令全体の実測最大値です。実際の最大消費量は入力、コンパイラ、呼び出し元で変わります。残高の処理や本番導入の前には、対象のプログラムで別途検証してください。

追加テストの `./tests/mpfr.sh 5000000` では二進8形式の積和・距離・平方根・余りを照合します。`python3 tests/kit.py ../rattle-kit` では、Rattle Wire の命令データを LiteSVM に渡し、軌道の記録と照合します。いずれも任意のテストです。

本家の Rattle も含めるには、[コンパイラを準備](Rattle.md#setup)して `RATTLE_HOME=../rattle/rattle ./verify.sh --native` を実行します。両方で同一の [rattle_float.rt](../rattle_float.rt) をビルドし、同じ命令データに対して返る結果と状態を照合します。[変換の比較](../tests/verify_targets.py)では、11形式の全110方向について5つの丸めモードと11種類の入力を使い、Python クライアントの結果も照合します。本家だけで API を検証する場合は `bazel test //tests:api_test` を使えます。

## Reproduce

The reference run used x86-64 Linux, stable Rust, Python 3.12, Node 24, [rattlec 0.4.0](https://github.com/RattleSolana/rattlec/tree/eee9c6df9c64ac21383cff5d95dbcc9b195991e5) and [solders 0.29.0](../requirements.txt). From the repository root, use the [setup commands](../README.md#verify), then choose the checks you need.

| Command | Coverage |
| --- | --- |
| `cargo test --locked --offline` | Dependency-free Rust API and documentation examples |
| `./verify.sh --quick` | Regeneration, Rust, native floating-point comparisons and Python/Node clients |
| `./verify.sh` | Quick checks plus Solana Rattle formatting, strict builds, VM checks, byte comparisons of the IDL and traces |
| `bazel test //tests:api_test` | Upstream Rattle API tests without the Solana SDK |
| `./verify.sh --native` | Adds upstream Rattle builds, API tests and byte-for-byte replay of the arithmetic test instructions |
| `./verify.sh --exhaustive` | Small-format scans, cross-radix exponent sweeps and larger VM samples |
| `./verify.sh --rust-sbf` | Adds an independent Solana Rust build and VM run |
| `./verify.sh --exhaustive --rust-sbf` | Combines both extended suites |

To enable `--rust-sbf` install [cargo-build-sbf](https://github.com/anza-xyz/cargo-build-sbf). The reference run used v4.6.0 with platform-tools v1.58, Rust 1.95.0-dev and `--arch v3`. The first build can download a large SDK. The program uses the SDK only in [tests/sbf](../tests/sbf/). The arithmetic crate itself has zero dependencies.

```sh
cargo install --locked --version 4.6.0 cargo-build-sbf --bin cargo-build-sbf
./verify.sh --rust-sbf
```

No test sends a transaction to a cluster. The IDL identifies the [demo](../demo.rt), while the uniform test instruction format in [vm_driver.py](../tests/vm_driver.py) is private to the tests.

## Upstream Rattle and Solana

Use [these setup instructions](Rattle.md#setup) and set `RATTLE_HOME` to the inner `rattle/` folder. The native targets use [Anthropic Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) and Bazel 9.3.1. The Solana targets use the independent `rattlec` toolchain. The native library and the Solana module are both built from [rattle_float.rt](../rattle_float.rt). The generator also emits the separate files for existing applications.

```sh
bazel test --override_module=rattle="$RATTLE_HOME" //tests:api_test
./verify.sh --native
./verify.sh --native --exhaustive --rust-sbf
```

On the verification machine, upstream's source bootstrap produced byte-identical stages 4 and 5. The resulting compiler's SHA-256 was `f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0`. Use this checksum to identify the local build.

Bazel built the library, both examples and the [native runner](../tests/native_io.rt) with the default proof checks. All five cases in [tests/api.rs](../tests/api.rs) passed with the native Rattle test harness and with Cargo. The two-file example returned zero on both targets.

The native runner and the LiteSVM program use the same [operation table](../tests/dispatch.py). Each 51-byte request contains a format tag, an operation tag, three little-endian 128-bit operands and a rounding mode. The [test driver](../tests/vm_driver.py) checks the VM against independent references and sends the identical requests in batches to the native program. It compares every bit of the result and the full 64-bit status, which also carries exponents and the sentinel for a missing integer result. Partial batches, missing responses and extra bytes are checked. The orbit and demo checks run separately on LiteSVM.

[The conversion comparison](../tests/verify_targets.py) adds 6,050 checks covering all 110 directions, all five rounding modes and 11 inputs per mode. It also checks the Python client. Each input is rounded to its source format first, so a signed zero, infinity or NaN is tested according to what the source format can represent.

In the full run, **4,674,054 result and status pairs matched** between upstream Rattle on Linux and Solana Rattle in LiteSVM. This is the sum of the first four rows below (4,668,004 calls) and the additional 6,050 conversions. Some inputs appear in multiple suites. The separate Solana Rust program passed 657,242 checks in LiteSVM.

The two compilers share the arithmetic source. Agreement between them is a check on portability. Independent rational, decimal and other numerical references check the arithmetic. Rattle's default safety checks do not establish correct rounding or full IEEE 754 conformance.

## What was checked

| Execution path | Inputs and independent reference | Result |
| --- | --- | ---: |
| Rattle binary, LiteSVM | Exact rational arithmetic, integer square roots, conversions, comparisons, flags, subnormal and boundary cases | 2,477,407 checks |
| Rattle decimal, LiteSVM | Python Decimal contexts, BID encodings, preferred exponents, integer roots, wide remainders and rounding flags | 1,446,987 checks |
| Rattle cross-radix, LiteSVM | Exact integer ratios and Decimal contexts across 48 directions, including special encodings | 699,770 conversions |
| Rattle binary construction, LiteSVM | Unsigned 128-bit coefficients, independent signs and signed 32-bit exponents | 43,840 checks |
| Solana Rust, LiteSVM | Dynamic input words and expected answers for seven operations in each format | 397,390 checks |
| Solana Rust cross-radix, LiteSVM | Each of the 48 directions, all rounding modes | 259,852 conversions |
| Rattle demo, LiteSVM | Binary32 and binary64 arithmetic, comparisons and conversions | 58,512 checks |
| Rattle orbit, LiteSVM | Each projected pair, next state and contact bit checked against an independent calculation | 2,640 steps |
| Native Rust, binary32 and binary64 | Host arithmetic and comparisons. Half the pairs exercise zeros and subnormals | 10,000,000 pairs per format |
| Native Rust, FP8 fused multiply-add | Complete triples × two formats × five modes, independent integer grid | 167,772,160 checks |
| Python and JavaScript | Decimal input, output, flags, Rattle literals and byte order | 26,862 vectors |
| Python and JavaScript | Every directed conversion between distinct formats, all five modes | 9,750 conversions |

The Solana Rattle program used for the first four rows contained all 11 formats and compiled to 56,143 instructions. [verify_formats.py](../tests/verify_formats.py) used `--samples 1024 --exhaustive` and [verify_decimal.py](../tests/verify_decimal.py) used `--samples 4096`. [verify_radix.py](../tests/verify_radix.py) used `--samples 1024 --exhaustive`. The [Cargo SBF harness](../tests/rust_sbf.py) used `--samples 1024`. It also checked that flipping a bit in the expected result caused a failure in each format.

The VM scan covers every 8- and 16-bit encoding for classification, neighbors, a binary32 round trip, square root and integral rounding. The last two use a mode selected per encoding. All ordered FP8 pairs are checked under nearest-even for addition, subtraction, multiplication, division, hypotenuse and both residue rules. Wider operands use a mix of deterministic boundaries, cancellation, halfway cases and seeded samples. Counts from different suites overlap.

### Direct conversions between binary and decimal

The cross-radix scan converts every encoding of both 8-bit formats, binary16 and bfloat16 to each decimal width. It exercises every possible effective exponent of a finite nonzero binary128 and every decimal128 storage exponent, with a seeded significand and one mode per exponent. Separate samples exercise all modes. The highest conversion cost observed in the Rattle dispatcher was 6,267 CU. The Rust harness peaked at 7,406 CU for conversion.

[radix.rt](../radix.rt) uses a table of 225 normalized powers of ten, one per 55 exponents. It reconstructs intermediate powers with an exact power of five. A binary destination gets at least 116 bits before rounding. A decimal destination gets at least 36 digits. Only the destination rounds.

Run `python3 tools/radix.py` to check the bounds independently of the VM. [The generator](../tools/radix.py) checks integer logarithms and bounds on all 12,288 decimal exponents and 32,878 effective binary exponents. The scaled multiplier error is at most four units. For each exponent, continued fraction convergents bound the distance from nonintegral results to the nearest integer for all significands below 2¹¹³. The minimum distance exceeds 19 units at the scale used by [the kernel](../src/radix.rt). This separation lets the kernel recognize exact inputs and halfway cases, even when the power of ten is approximate.

### Berkeley SoftFloat

The [optional Rust comparator](../tests/softfloat.rs) links an external build of [Berkeley SoftFloat](https://github.com/ucb-bar/berkeley-softfloat-3/tree/c7108fe3ed4138751b141840b1cc359af0f1d445) on little-endian x86-64 Linux. No SoftFloat source is bundled. Set `SOFTFLOAT_LIB` to the absolute path of `softfloat.a`.

```sh
work=$(mktemp -d)
git clone https://github.com/ucb-bar/berkeley-softfloat-3.git "$work/softfloat"
git -C "$work/softfloat" checkout c7108fe3ed4138751b141840b1cc359af0f1d445
make -C "$work/softfloat/build/Linux-x86_64-GCC" -j4
export SOFTFLOAT_LIB="$work/softfloat/build/Linux-x86_64-GCC/softfloat.a"
./tests/softfloat.sh 2000000
```

For `f16`, `bf16`, `f32`, `f64`, `f80` and `f128`, the run used 2,000,000 deterministic triples per mode per format, plus a scan of 16-bit inputs. It compared rounded addition, subtraction, multiplication, division and square root, plus fused multiply-add where available (except x87), integral rounding and nearest-even remainder (except bfloat16). NaN result payloads are canonicalized before comparison. Exception bits are checked separately. The reference uses tininess after rounding and full extended precision.

For the complete binary16 and bfloat16 pair scan, run the following separately. It can take considerably longer. Each invocation processes 2³² ordered pairs. Optional arguments after the mode are the start and exclusive end of the first-operand range, from 0 to 65,536.

```sh
set -e
for format in f16 bf16; do
    for mode in 0 1 2 3 4; do
        ./tests/softfloat.sh --pairs "$format" "$mode"
    done
done
```

All 2 × 5 × 2³² × 4 = **171,798,691,840** comparisons of addition, subtraction, multiplication and division passed, including status checks. These are host calls into the same arithmetic kernels.

### MPFR

The [MPFR comparator](../tests/mpfr.c) requires a C compiler and MPFR and GMP development files on 64-bit Linux. The reference run used [MPFR 4.2.2](https://www.mpfr.org/) and GMP 6.3.0. The helper decodes raw words directly into exact MPFR values. It sets the exponent range and precision of each destination and applies `mpfr_subnormalize` to handle gradual underflow.

```sh
./tests/mpfr.sh 5000000
```

Each finite input triple gives 13 checks. Fused multiply-add, hypotenuse and square root use nearest-even, toward zero, toward −∞ and toward +∞. The square root input is the absolute value of the first operand. IEEE remainder uses its fixed nearest-even quotient rule with a nonzero divisor. Across eight binary formats, **520,000,000** comparisons passed. The checks include zero signs, overflow and inexact flags. The underflow bit is checked in the SoftFloat and VM suites because MPFR may flag an exact subnormal during subnormalization.

### GCC decimal BID

The [C reference](../tests/bid.c) uses `_Decimal32`, `_Decimal64` and `_Decimal128` with GCC's BID runtime. The [Rust comparator](../tests/bid.rs) checks result words under five modes after canonicalizing NaN payloads. The reference run used GCC 14.2.0 on x86-64 Linux.

```sh
./tests/bid.sh 30000000
```

The three widths × five modes × 30,000,000 sampled pairs × four operations gave **1,800,000,000** matching results, in addition to fixed cases. The separate VM suite checks decimal flags. The GCC comparison does not compare flags.

### GCC casts between binary and BID

```sh
./tests/bid.sh --radix 5000000
```

[The cast comparison](../tests/radix.c) uses GCC's `float`, `double`, x87 `long double` and `_Float128` in both directions with the three decimal widths. It uses canonical BID operands and valid x87 words. Out-of-range BID coefficients are checked separately as zeros in the VM and [Rust API tests](../tests/api.rs).

Of 24 directions × 5 modes × 5,000,000 inputs, **599,997,618** result words agreed after canonicalizing NaNs. The other **2,382** were exact integers converted to `d128` under a mode directed toward smaller magnitude. The GCC 14.2.0 result had a coefficient one unit too small for 2,075 binary32, 283 binary64, 11 x87 and 13 binary128 inputs. Each discrepancy was checked by [independently decoding the input](../tests/check_casts.py) and constructing the preferred exact decimal encoding using only integers. Every reconstruction matched Rattle Float. The script fails on any unexplained difference.

For example, binary32 `0x799933a6` is exactly 99433621765074028779603472060252160. A 34-digit coefficient and exponent +1 preserve the entire value. Rattle Float returns `0x3043ea3ee00000000000000000000000` with no flags. The GCC cast toward zero returned `0x3043ea3edfffffffffffffffffffffff`.

## Observed compute units

The dispatcher figures use the individual modules, as in `./verify.sh --exhaustive`. The portable module used with `--native` changes the compiled dispatch layout and can change CU consumption for the same arithmetic. The demo uses its own program in both runs.

The first table comes from the demo's single-operation instructions. Peaks include instruction dispatch, account handling and logging.

| Format | Add | Subtract | Multiply | Divide | Square root |
| --- | ---: | ---: | ---: | ---: | ---: |
| `f32` | 774 | 783 | 771 | 743 | 638 |
| `f64` | 807 | 813 | 840 | 915 | 1,569 |

The larger test dispatcher always reads three 128-bit input fields and a mode and logs a 128-bit result plus status. These are sample maxima from the extended suites. The [orbit table](../README.md#compare-values-and-replay-an-orbit) measures a different workload.

| Format | Add | Multiply | Divide | Square root | Fused multiply-add | Hypotenuse | Remainder |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `e4m3fn` | 858 | 880 | 856 | 761 | 2,680 | 2,815 | 1,633 |
| `e5m2` | 778 | 783 | 786 | 700 | 2,520 | 2,680 | 1,512 |
| `f16` | 816 | 835 | 801 | 755 | 3,052 | 2,811 | 1,625 |
| `bf16` | 814 | 820 | 799 | 737 | 2,774 | 2,801 | 1,824 |
| `f32` | 830 | 825 | 805 | 757 | 2,864 | 2,872 | 1,971 |
| `f64` | 848 | 886 | 968 | 1,687 | 2,758 | 2,973 | 6,091 |
| `f80` | 1,895 | 1,881 | 2,478 | 2,510 | 4,058 | 4,084 | 12,390 |
| `f128` | 1,809 | 2,021 | 2,319 | 2,410 | 2,870 | 4,073 | 32,675 |
| `d32` | 4,340 | 2,287 | 3,271 | 2,906 | 5,413 | 6,683 | 3,353 |
| `d64` | 4,030 | 2,756 | 4,891 | 2,894 | 5,418 | 7,181 | 9,651 |
| `d128` | 4,237 | 4,043 | 9,149 | 4,394 | 5,644 | 9,906 | 62,864 |

Large exponent gaps can make remainder expensive. Always measure a complete transaction with representative inputs. The measurements cover the sampled inputs. Worst-case bounds and an independent security audit remain open.

## Rattle Kit

[tests/kit.py](../tests/kit.py) builds the demo from source and loads a local copy of [Rattle Kit](https://github.com/mk-murayama/rattle-kit/tree/882546a539c6917aea5ade662f41fe43a8719b11). It checks the generated IDL, encodes each instruction with Rattle Wire and verifies the byte order before running it in LiteSVM. Each of the **2,640** projected coordinate pairs, contact bits and CU measurements matched the browser trace.

```sh
work=$(mktemp -d)
git clone https://github.com/mk-murayama/rattle-kit.git "$work/kit"
git -C "$work/kit" checkout 882546a539c6917aea5ade662f41fe43a8719b11
python3 tests/kit.py "$work/kit"
```

A checkout of Rattle Float with the initial commit can also compare IDLs. With the earlier IDL, Rattle Diff in strict mode reported nine added instructions and no changes to the first 24.

```sh
git show f1e2b5ff1cd5afc324ca89de795550a3f91dbaa1:demo.json > "$work/before.json"
python3 tests/kit.py "$work/kit" --before "$work/before.json"
```

## Browser and generated assets

[Browser checks](../tests/browser.py) use a temporary loopback server and headless Chromium. After loading the page they put the browser offline and check both languages, widths from 320 to 1,350 pixels, copy and validation behavior, precision switching, stepping, playback and contact jumps. The bundled file makes a single document request.

```sh
python -m pip install playwright
python -m playwright install chromium
python3 tools/standalone.py
python3 tests/browser.py
python3 tests/browser.py Rattle-Float.html
```

To change the arithmetic, edit the kernels in [src/](../src/) and the wrapper generator in [tools/](../tools/). Regenerate from the repository root with the pinned compiler and bindings.

```sh
python3 tools/generate.py
rattlec build portable.rt --strict -o portable.so
rattlec build example.rt --strict -o example.so
rattlec build precision.rt --strict -o precision.so
rattlec build demo.rt --strict -o demo.so --idl demo.json
python3 test_vm.py
./verify.sh
```

The demo's first 24 instruction definitions retain the argument layouts, tags and signing requirements from [the original binary32/64 version](https://github.com/mk-murayama/rattle-float/commit/f1e2b5ff1cd5afc324ca89de795550a3f91dbaa1). The binary64 sine constant now rounds the exact angle directly. The replay data uses format names and includes drift, so use the matching viewer and trace together.

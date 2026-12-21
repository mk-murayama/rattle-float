# Rattle Float

**[本家 Rattle](https://github.com/anthropics/rattle)、[Solana 版 Rattle](https://github.com/RattleSolana/rattlec)、Rust で、整数演算だけを使って浮動小数点を扱えます。** 二進8形式と十進3形式に対応し、全110方向で直接変換できます。演算ライブラリはヒープ、浮動小数点命令、システムコール、外部ライブラリを使いません。

[English](README.md) · [ZIP をダウンロード](https://github.com/mk-murayama/rattle-float/archive/refs/heads/main.zip) · [Rattle 導入手順](docs/Rattle.md#日本語) · [API リファレンス](docs/API.ja.md) · [検証方法と実測値](docs/verification.md) · [MIT](LICENSE)

## どの精度を使うか

- **回転・投影・衝突判定には `f64`** が出発点です。JavaScript の `Number` や一般的な Python の `float` と同じ倍精度です。保存容量を抑えたい場合は `f32` でも必要な精度を保てるか試せます。
- **小さな差を残したいときは `f128`** を使えます。有効113ビットで、十進で約34桁です。1 に 2⁻¹¹² を足した違いを保持できます。
- **`0.1` を正確に表すには `d64` や `d128`** が適しています。最初から十進文字列、または整数の係数と10の指数を渡します。既存の `f64` から変換すると、すでに生じた丸め誤差も引き継ぎます。

| モジュール | 形式 | 格納型 | 有効桁 | 正の最小値 |
| --- | --- | --- | ---: | ---: |
| `f128` | 四倍精度 binary128 | `u128` | 113 ビット | 2⁻¹⁶⁴⁹⁴ |
| `f80` | x87 拡張精度 | `u128` の下位80ビット | 64 ビット | 2⁻¹⁶⁴⁴⁵ |
| `f64` | 倍精度 binary64 | `u64` | 53 ビット | 2⁻¹⁰⁷⁴ |
| `f32` | 単精度 binary32 | `u32` | 24 ビット | 2⁻¹⁴⁹ |
| `f16` | 半精度 binary16 | `u16` | 11 ビット | 2⁻²⁴ |
| `bf16` | bfloat16 | `u16` | 8 ビット | 2⁻¹³³ |
| `e4m3fn` | FP8 E4M3FN | `u8` | 4 ビット | 2⁻⁹ |
| `e5m2` | FP8 E5M2 | `u8` | 3 ビット | 2⁻¹⁶ |
| `d128` | decimal128 BID | `u128` | 34 桁 | 10⁻⁶¹⁷⁶ |
| `d64` | decimal64 BID | `u64` | 16 桁 | 10⁻³⁹⁸ |
| `d32` | decimal32 BID | `u32` | 7 桁 | 10⁻¹⁰¹ |

有効桁を p とすると、二進は −2ᵖ から +2ᵖ、十進は −10ᵖ から +10ᵖ のすべての整数を正確に表せます。どの形式も精度には上限があります。たとえば 1/3 は `d128` でも丸めが必要です。トークンの残高は最小単位の整数で管理してください。

## Rattle から使う

[`rattle_float.rt` をダウンロード](https://raw.githubusercontent.com/mk-murayama/rattle-float/main/rattle_float.rt)して、プログラムの隣に置きます。[サンプルの `portable.rt`](portable.rt) と合わせた2ファイルを、本家と Solana の両方でそのまま使えます。十進の `0.1 + 0.2` が正確に `0.3` になり、その値を二進の倍精度に変換すると `INEXACT` が立つことを確認できます。

```rust
mod rattle_float;
use rattle_float::decimal::d64;
use rattle_float::float::{f64, flags, rounding};
use rattle_float::radix;
```

| 実行環境 | リポジトリのルートで実行するコマンド | 開始関数 |
| --- | --- | --- |
| [本家 Rattle](https://github.com/anthropics/rattle) の x86-64 Linux 版 | `bazel run //:portable` | `main` |
| [Solana 版 Rattle](https://github.com/RattleSolana/rattlec) 0.4.0 | `rattlec build portable.rt --strict -o portable.so` | `entrypoint` |

本家では[コンパイラの準備](docs/Rattle.md#setup)が必要です。既定の場所は `../rattle/rattle/build/rattle` です。別の場所に置いた場合は `bazel run --override_module=rattle="$RATTLE_HOME" //:portable` を使います。成功すると 0 を返します。Solana のコマンドはビルドまで行い、`./verify.sh` で LiteSVM 上の実行結果を確認できます。

### 本家 Rattle のパッケージとして使う

[Bazel の依存先に `@rattle_float//:rattle_float` を追加](docs/Rattle.md#dependency)すると、各形式をクレート直下から読み込めます。[本家専用の例](examples/native/src/main.rt)は `bazel run //examples/native` で実行できます。演算ライブラリの依存先は本家の `core` だけです。

```rust
use rattle_float::{d64, f64 as binary64, flags, radix, rounding};

fn price() -> u64 {
    let amount = d64::from_parts(false, 3, -1);
    let (bits, status) = radix::d64_to_f64_round(amount, rounding::NEAREST_EVEN);
    assert_eq!(status, flags::INEXACT);
    assert_eq!(bits, binary64::from_ratio(3, 10));
    bits
}
```

本家の組み込み型 `f64` には `f64::from_bits(price())` で結果を渡せます。どちらの環境でも、ライブラリが扱う値は符号なし整数に格納したビット列です。浮動小数点の加算は `binary64::add(a, b)` と書きます。通常の `a + b` は生の整数ビット列を加算します。

### Solana で必要なモジュールだけ使う

二進なら [float.rt](float.rt)、十進なら [decimal.rt](decimal.rt) を自分のプログラムと同じディレクトリにコピーします。両方を同時に使うこともできます。次の例は演算結果を Solana のログに出力します。

```rust
#![dialect(Rust)]
mod float;
mod decimal;
use float::{f64, f128, rounding};
use decimal::d64;

fn entrypoint() -> u64 {
    let next = f128::add(f128::ONE, f128::EPSILON);
    let (narrow, status) = f64::from_f128_round(next, rounding::NEAREST_EVEN);
    let tenth = d64::from_parts(false, 1, -1);
    let sum = d64::add(tenth, d64::from_ratio(2, 10));
    sol::log_u64(next as u64, (next >> 64) as u64, narrow, status as u64, sum);
    0
}
```

ログの先頭2語は 1 + 2⁻¹¹² の下位・上位64ビットです。次の2語は `f64` に丸めた値 1 と、差が失われたことを示す `INEXACT` です。最後の1語は十進の 0.3 を表します。

Solana 上で二進と十進を相互変換するときは、両ファイルに加えて [radix.rt](radix.rt) をコピーし、`mod radix;` を宣言します。たとえば `radix::d64_to_f128(tenth)` で十進の 0.1 を四倍精度に直接変換できます。丸めは最後の1回だけです。二進だけ、または十進だけを使う場合は `radix.rt` を省略できます。

[二進の最小例](example.rt)は `float.rt` だけで動きます。[組み合わせ例](precision.rt)は3ファイルを使い、途中で `f64` を経由すると `f32` の結果が1段階ずれる例を示します。

```sh
rattlec build example.rt --strict -o example.so
rattlec build precision.rt --strict -o precision.so
```

## Rust から使う

[`no_std` の Rust クレート](lib.rs) は Rattle 版と同じソースを使います。Cargo から GitHub のリポジトリを直接参照できます。

```sh
cargo add rattle-float --git https://github.com/mk-murayama/rattle-float
```

```rust
use rattle_float::{d64, flags, rounding};

let price = d64::from_parts(false, 1005, -3);  // 1.005
let (cents, status) = d64::quantize_round(price, -2, rounding::NEAREST_EVEN);
assert_eq!(d64::coefficient(cents), Some(100));
assert_eq!(d64::exponent(cents), Some(-2));    // 1.00
assert_eq!(status, flags::INEXACT);

let half = d64::from_parts(false, 5, -1);
assert_eq!(rattle_float::radix::d64_to_f64(half), 0x3fe0_0000_0000_0000);
```

## ブラウザで精度と軌道を比べる

ZIP を展開して [index.html](index.html) を開きます。ブラウザでローカルファイルを開けない場合は、展開先で `python3 -m http.server 8000 --bind 127.0.0.1` を実行し、`http://127.0.0.1:8000/` を開いてください。

**精度比較**では、入力した十進文字列をブラウザ内の整数演算で変換します。`0.1`、`1 + 2⁻¹¹²`、`2⁵³ + 1` を試してみてください。形式を選ぶと、Rattle 用の定数、送信用のリトルエンディアンのバイト列、格納値の正確な十進表記をコピーできます。`python3 tools/standalone.py` で、1ファイルで使える HTML も作れます。

[![0.1 を11形式で表した値、誤差、格納ビット列の比較](docs/preview-ja.png)](index.html)

**軌道再生**では、各形式で計算した240ステップの記録を再生します。[demo.rt](demo.rt) が事前に求めた正弦と余弦で点を1回につき1.5度回転させ、XY 平面に透視投影して円との衝突を判定します。[test_vm.py](test_vm.py) が LiteSVM の出力を次の命令に渡します。ブラウザは[記録済みの結果](trace.js)を再生します。ウォレットと RPC 接続は不要です。

[![四倍精度で最初の衝突を検出した192フレーム目](docs/orbit-ja.png)](index.html#orbit)

| 形式 | 240ステップ後のずれ | 衝突したフレーム | 1ステップの最大消費 CU |
| --- | ---: | ---: | ---: |
| `f16` | 5.94 × 10⁻² | 192〜202 | 5,822 |
| `bf16` | 7.84 × 10⁻² | 192〜199 | 5,767 |
| `f32` | 2.63 × 10⁻⁶ | 192〜201 | 5,622 |
| `f64` | 3.44 × 10⁻¹⁵ | 192〜201 | 6,138 |
| `f80` | 2.18 × 10⁻¹⁸ | 192〜201 | 19,287 |
| `f128` | 1.12 × 10⁻³² | 192〜201 | 17,260 |
| `d32` | 4.94 × 10⁻⁶ | 192〜201 | 33,072 |
| `d64` | 5.06 × 10⁻¹⁵ | 192〜201 | 35,321 |
| `d128` | 5.07 × 10⁻³³ | 192〜201 | 56,122 |
| `e4m3fn` | 0.5 | なし | 6,904 |
| `e5m2` | 0.25 | なし | 5,522 |

ずれは、投影前の最終位置から初期位置 (1, 0) までの距離です。FP8 では小さな変化が丸め落とされ、点が途中で止まります。CU はこのデモで観測した最大値で、命令の振り分け、アカウント確認、ログ出力を含みます。実際に使うプログラムと入力で計算量を確認してください。

## クライアント側で値を作る

[Python](rattle_float.py) と [JavaScript](float.js) は、二進と十進の間も含め、異なる11形式間の全110方向の変換に対応します。入力値が先に丸まらないよう、文字列を渡します。

```sh
python3 rattle_float.py all 0.1
python3 rattle_float.py f128 -1e-4932 --round down
python3 rattle_float.py f64 0x3fb999999999999a --exact
python3 rattle_float.py d128 0x3fb999999999999a --from f64
```

```js
const rf = require("./float.js");
const {bits, flags} = rf.encode("0.1", "f128");
const bytes = rf.wire(bits, "f128");
console.log(rf.literal(bits, "f128"), flags);
console.log(rf.decode(rf.fromWire(bytes, "f128"), "f128"));
```

## 手元で検証する

```sh
# Rust、Python 3.12、Node 22 以降でホスト側を確認
./verify.sh --quick

# Solana の rattlec と LiteSVM で確認
cargo install --locked --git https://github.com/RattleSolana/rattlec --rev eee9c6df9c64ac21383cff5d95dbcc9b195991e5 rattlec
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./verify.sh

# 本家のコンパイラを用意した場合は、同じ入力でビット列と状態を照合
RATTLE_HOME=../rattle/rattle ./verify.sh --native
```

Solana Rust 版のビルド、総当たり検証、ブラウザテスト、Berkeley SoftFloat・MPFR・GCC との照合手順を[検証資料](docs/verification.md)にまとめています。[Rattle Kit との互換性テスト](docs/verification.md#rattle-kit)では、命令定義の差分と Rattle Wire で送信した軌道計算の結果も確認できます。演算を変更するときは [src/](src/) を編集し、`python3 tools/generate.py` を実行して配布ファイルを更新してください。

丸め、特殊値、IEEE 754 の対応範囲、バイト列の仕様は [API リファレンス](docs/API.ja.md)を参照してください。独立したプロジェクトで、第三者によるセキュリティ監査は受けていません。[不具合を報告する](https://github.com/mk-murayama/rattle-float/issues)

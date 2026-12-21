# Rattle Float

[Rattle](https://github.com/RattleSolana/rattlec) で書いた Solana プログラムから、単精度と倍精度の浮動小数点演算を使えます。[float.rt](float.rt) をプログラムと同じディレクトリへコピーしてください。ライブラリの計算に使うのは整数演算だけで、外部依存やシステムコールはありません。

[English](README.md) · [ZIP をダウンロード](https://github.com/mk-murayama/rattle-float/archive/refs/heads/main.zip) · [最小の実行例](example.rt)

## 精度の違いを試す

1 に 2⁻⁵² を加えてみます。倍精度では 1 より大きい、隣の表現可能な値になります。これを単精度に変換すると 1 に丸まります。

```rust
#![dialect(Rust)]
mod float;
use float::{f32, f64};

fn entrypoint() -> u64 {
    let step = f64::div(f64::ONE, f64::from_u64(1u64 << 52));
    let next = f64::add(f64::ONE, step);
    let rounded = f32::from_f64(next);
    sol::log_u64(next, rounded as u64, 0, 0, 0);
    0
}
```

`rattlec build example.rt --strict -o example.so` でビルドします。LiteSVM でのログの先頭2語は、倍精度の `0x3ff0000000000001`（1.0000000000000002）と単精度の `0x3f800000`（1.0）です。

| モジュール | 格納型 | 有効ビット数 | 連続する整数を正確に表せる範囲 | 同じ値に復元できる10進表示の桁数 |
| --- | --- | ---: | --- | ---: |
| `f32` | `u32` | 24 | −2²⁴ 〜 2²⁴ | 最大9桁 |
| `f64` | `u64` | 53 | −2⁵³ 〜 2⁵³ | 最大17桁 |

`f64` は JavaScript の Number や一般的な Python の float と同じ精度です。Rattle では IEEE 754 のビット列を整数に格納します。3.0 は `f64::from_i64(3)` で作ります。生の整数 `3` を渡すと、3 × 2⁻¹⁰⁷⁴ を表すビット列として解釈されます。加算には `f64::add(a, b)` を使います。通常の `a + b` は整数の加算です。

## ブラウザで見比べる

ZIP を展開して [index.html](index.html) を開きます。一時停止して **f32** と **f64** を切り替えると、同じフレームの座標、符号・指数部・仮数部、消費 CU を比較できます。「最初の衝突へ移動」で192フレーム目に移動します。どちらの精度でも192〜201フレーム目に点が判定円に入ります。

[demo.rt](demo.rt) は、あらかじめ求めた正弦と余弦で点を1回あたり1.5度回転させ、傾けた単位円を透視投影して、点と円の衝突を判定します。[test_vm.py](test_vm.py) が LiteSVM の出力を次のステップに渡します。ブラウザは[記録済みの座標と判定結果](trace.js)をオフラインで再生します。ウォレットや RPC は不要です。

| 240ステップの測定結果 | 単精度 | 倍精度 |
| --- | ---: | ---: |
| 1周後の投影前の座標と始点 (1, 0) の距離 | 2.63 × 10⁻⁶ | 3.70 × 10⁻¹⁵ |
| 1ステップの最大消費 CU | 5,713 | 6,318 |

## API

| 用途 | `f32` | `f64` |
| --- | --- | --- |
| 定数 | `ZERO`, `ONE`, `PI`, `INFINITY`, `NAN` | 同名 |
| 演算 | `add(a,b)`, `sub(a,b)`, `mul(a,b)`, `div(a,b)`, `sqrt(x)` | 同名 |
| 符号・分類 | `neg(x)`, `abs(x)`, `is_finite(x)`, `is_nan(x)` | 同名 |
| 数値比較 | `eq(a,b)`, `lt(a,b)`, `le(a,b)` | 同名 |
| 整数から | `from_i32(n)`, `from_u32(n)` | `from_i64(n)`, `from_u64(n)` |
| 整数へ（戻り値は `Option`） | `to_i32(x)`, `to_u32(x)` | `to_i64(x)`, `to_u64(x)` |
| 精度の変換 | `f32::from_f64(x)` | `f64::from_f32(x)` |

- 丸めは最近接偶数丸めです。非正規化数、符号付きゼロ、無限大に対応します。有限の非ゼロ値をゼロで割ると符号付き無限大になり、0/0 や負数の平方根は NaN になります。
- 演算と精度変換で生じる NaN は `0x7fc00000` または `0x7ff8000000000000` に統一します。符号操作は NaN のペイロードを保持します。NaN を含む比較はすべて偽です。正と負のゼロは等しいと判定します。
- 整数への変換はゼロ方向に小数部を切り捨てます。非有限値や範囲外の結果は `None` です。符号なし整数への変換では −0 を除く負の入力も拒否します。
- IEEE 754 のうち上記の演算に対応します。丸めモードの変更、例外フラグ、10進数の厳密な計算には対応していません。トークン残高には最小単位の整数を使ってください。本ライブラリは未監査です。

[デモの IDL](demo.json) はリトルエンディアンの整数を受け取ります。[JavaScript の例](README.md#passing-values-from-a-client)のように、DataView で浮動小数点のバイト列を直接書き込めます。64ビットのログを読む際は、16進文字列を `BigInt` に渡すと全ビットを保持できます。

## 検証

Linux、Git、Rust、Python 3.12 の環境で、リポジトリのルートから実行します。

```sh
cargo install --locked --git https://github.com/RattleSolana/rattlec --rev eee9c6df9c64ac21383cff5d95dbcc9b195991e5 rattlec
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./verify.sh
```

同じ [float.rt](float.rt) を Rust としてコンパイルし、各精度1,000万組の入力で標準型と照合します。次にコンパイルした sBPF を LiteSVM で実行し、最小例、演算・比較・変換58,512件、軌道計480フレームを確認します。IDL と再生データの再生成結果も照合します。

| 実測した最大 CU | 加算 | 減算 | 乗算 | 除算 | 平方根 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 単精度 | 910 | 918 | 862 | 870 | 693 |
| 倍精度 | 949 | 954 | 935 | 1,075 | 1,491 |

この値はデモの命令振り分け、アカウント検査、ログ出力を含む測定値です。実際の消費 CU は入力やコンパイラ、呼び出し元により変わります。

[MIT ライセンス](LICENSE) · [不具合を報告](https://github.com/mk-murayama/rattle-float/issues)

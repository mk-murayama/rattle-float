# API と数値の表現

[English](API.md) · [形式一覧](../README.ja.md) · [検証と測定](verification.md)

[本家 Rattle のパッケージ](Rattle.md#dependency)と Rust クレートでは `use rattle_float::{d64, f64, flags, rounding};` のように各形式をクレート直下から読み込みます。組み込みの `f64` 型を併用する場合は、ライブラリのモジュールに `f64 as binary64` のように別名を付けます。

[1ファイル版](Rattle.md#portable)では `mod rattle_float;` を宣言し、`use rattle_float::float::{f64, flags, rounding};` や `use rattle_float::decimal::d64;` を使います。Solana で分割ファイルを使う場合は `mod float;`、`mod decimal;` を引き続き利用できます。

以下では、形式ごとに決まる符号なし整数の格納型を `T` と書きます。演算間で丸めモードや例外の状態を共有しません。

## 全形式に共通の関数

| 呼び出し | 結果 |
| --- | --- |
| `add(a,b)`、`sub(a,b)`、`mul(a,b)`、`div(a,b)` | 加算、減算、乗算、除算 |
| `sqrt(x)`、`recip(x)` | 平方根、逆数 |
| `mul_add(a,b,c)` | 融合積和演算。a × b + c を計算して最後に1回だけ丸める |
| `hypot(x,y)` | √(x² + y²)。途中の二乗による桁あふれを避けて最後に1回だけ丸める |
| `rem(a,b)` | 商をゼロ方向に丸めた整数を n とし、a − n × b を返す |
| `remainder(a,b)` | 商を最近接・偶数丸めした整数を n とし、a − n × b を返す |
| `trunc(x)`、`floor(x)`、`ceil(x)` | ゼロ方向、負の無限大方向、正の無限大方向に丸めた整数値を形式 T で返す |
| `round(x)`、`round_ties_even(x)` | 最も近い整数値。ちょうど中間のとき、前者はゼロから遠く、後者は偶数へ丸める |
| `min(a,b)`、`max(a,b)` | 一方だけが NaN なら他方を選ぶ。両方がゼロなら min は −0、max は +0 を優先 |
| `neg(x)`、`abs(x)`、`copysign(a,b)` | 符号ビットだけを変更。最後の関数は b の符号を a にコピー |
| `eq(a,b)`、`lt(a,b)`、`le(a,b)` | 数値として等しい、より小さい、以下。NaN が含まれるとすべて偽。±0 は等しい |
| `next_up(x)`、`next_down(x)` | 表現可能な隣の数を大きい方向、小さい方向に返す |
| `is_zero`、`is_subnormal`、`is_normal`、`is_finite` | ゼロ、非正規数、正規数、有限数を判定 |
| `is_infinite`、`is_nan`、`is_signaling_nan`、`is_sign_negative` | 無限大、NaN、シグナリング NaN、負の符号ビットを判定 |

共通定数は `ZERO`、`NEG_ZERO`、`ONE`、`EPSILON`、`MIN_SUBNORMAL`、`MIN_POSITIVE`（正の最小正規数）、`MIN`（最も負の有限数）、`MAX`、`NAN`、`PI`、`TAU`、`E` です。`e4m3fn` 以外は `INFINITY` と `NEG_INFINITY` も使えます。`EPSILON` は 1 とその次に大きい値の間隔です。

## 丸めモードと例外フラグ

既定は最近接・偶数丸めです。関数名の末尾に `_round` を付け、最後の引数に `mode: u8` を渡すと、結果とフラグの組 `(T, u8)` を受け取れます。対応する関数は `add`、`sub`、`mul`、`div`、`sqrt`、`mul_add`、`hypot`、指数の調整、整数や分数からの入力、形式間の変換、`from_parts`、`quantize` です。逆数の丸め方向を指定するには `div_round(ONE, x, mode)` を使います。

`round_integral(x, mode)`、`rem_status(a,b)`、`remainder_status(a,b)` も結果とフラグの組を返します。余りを求める関数では、商の桁数が形式の精度を超えても、表の規則で余りを計算します。

| `rounding` 定数 | 値 | 丸め方 |
| --- | ---: | --- |
| `NEAREST_EVEN` | 0 | 最近接。中間は末尾が偶数になる側 |
| `TO_ZERO` | 1 | ゼロ方向 |
| `DOWN` | 2 | 負の無限大方向 |
| `UP` | 3 | 正の無限大方向 |
| `NEAREST_AWAY` | 4 | 最近接。中間はゼロから遠い側 |

| `flags` のビット | 値 | 意味 |
| --- | ---: | --- |
| `INEXACT` | 1 | 丸めで値が変わった |
| `UNDERFLOW` | 2 | 正規数の範囲より小さく、丸めで精度を失った |
| `OVERFLOW` | 4 | 丸めた結果が有限範囲を超えた |
| `DIV_BY_ZERO` | 8 | 有限の非ゼロ値をゼロで割った |
| `INVALID` | 16 | 無効な演算、シグナリング NaN、未対応の丸めモード |

フラグは演算ごとに返ります。`if status & flags::INEXACT != 0 { ... }` のように調べられます。複数の演算で発生したフラグはビット OR でまとめられます。

オーバーフローでは `INEXACT` も立ち、丸め方向に応じて無限大か有限の端の値を返します。微小な値の判定は二進では指数範囲を制限せずに所定の精度に丸めた後、十進では General Decimal Arithmetic に従って丸める前に行います。正確に表せる非正規数にはフラグが立ちません。0/0 や負数の平方根は規定の静かな NaN と `INVALID` を返します。

## 値の作成と変換

- `from_i8` から `from_i128`、`from_u8` から `from_u128` は、それぞれ 8・16・32・64・128 ビットの整数に対応します。`to_i8` から `to_u128` はゼロ方向に切り捨てて `Option<整数型>` を返します。非有限値や切り捨て後の範囲外は `None` です。符号なし整数への変換では、−0 以外の負の入力も拒否します。
- `from_ratio(n: i64, d: i64)`、`from_ratio_u64`、`from_ratio_i128`、`from_ratio_u128` は、正確な分数を1回だけ丸めます。たとえば `f64::from_ratio(1, 10)` で 0.1 に最も近い倍精度の値を作れます。
- 同じ基数の変換は `f128::from_f16(x)`、`bf16::from_f80(x)`、`d32::from_d128(x)` のように**変換先**を先に書きます。二進56方向と十進6方向があります。
- 二進と十進をまたぐ48方向には `use rattle_float::radix;` を使います。分割ファイルの場合は [radix.rt](../radix.rt) を追加し、`mod float; mod decimal; mod radix;` を宣言します。関数名は `radix::d64_to_f128(x)`、`radix::f128_to_d32_round(x, rounding::DOWN)` のように変換元から書きます。変換先の精度で1回だけ丸めます。二進から十進へ正確に変換できる整数は指数 0 を優先し、小数は不要な小数末尾のゼロを除きます。丸めが必要なときは利用可能な桁数を使います。
- [組み合わせ例](../precision.rt)の 1.000000059604644775390625000000001 を `d128` から `f32` に直接変換すると `0x3f800001` です。先に `f64` に変換するとちょうど中間値になるため、`f32` の最近接・偶数丸めでは `0x3f800000` になります。
- 符号だけを変える関数は他のビットを保持します。算術演算の NaN は規定の値に統一します。`hypot` では静かな NaN より無限大が優先されます。シグナリング NaN の演算では `INVALID` が立ちます。`mul_add` の積が 0 × 無限大のときは、加数が静かな NaN でも無効です。
- 数値の比較には `eq` などを使ってください。符号付きゼロや末尾のゼロの桁数が異なる十進数は、値が等しくてもビット列が異なります。

### 二進形式

`MANTISSA_DIGITS` は先頭の1を含む有効ビット数です。`from_parts(negative: bool, coefficient: u128, e: i32)` は、符号付きの係数に 2<sup>e</sup> を掛けた値を丸めます。たとえば `f128::from_parts(false, 1, -112)` は `f128::EPSILON` と等しくなります。`scalbn(x,n: i32)` は x を 2ⁿ 倍します。`frexp(x)` は有限の非ゼロ値を、0.5 ≤ |m| < 1 かつ x = m × 2ᵉ を満たす `(m,e)` に分解します。

- `f80` は x87 形式で、ビット79が符号、78〜64が指数、63が明示的な整数ビット、62〜0が仮数の小数部です。`u128` の上位48ビットはゼロにしてください。`canonicalize` は疑似非正規数を通常の表現に直します。上位48ビットがゼロでない場合などの未対応の符号化は、算術演算でシグナリング NaN として扱います。`is_canonical` で確認できます。
- `e4m3fn` は無限大を持たず、最大有限値は 448 です。`0x7f` と `0xff` は NaN です。有限範囲側への丸めでオーバーフローしたときは ±448、それ以外のオーバーフローでは NaN になります。有限の非ゼロ値をゼロで割ると NaN と `DIV_BY_ZERO` を返します。無限大からの変換は無効です。`next_up(MAX)` と `next_down(MIN)` は端の値にとどまります。
- `e5m2` では無限大を扱え、最大有限値は 57,344 です。どちらの FP8 も FNUZ とは符号化が異なります。

### 十進形式

`d32`・`d64`・`d128` は十進の係数を二進整数で格納する BID 形式です。DPD とはビット配置が違うので、外部で読み込むときは BID に対応した処理を使ってください。

| 形式 | `DIGITS` | `MIN_QUANTUM` | `MAX_QUANTUM` | 正規数の調整済み指数 |
| --- | ---: | ---: | ---: | --- |
| `d32` | 7 | −101 | 90 | −95 〜 96 |
| `d64` | 16 | −398 | 369 | −383 〜 384 |
| `d128` | 34 | −6176 | 6111 | −6143 〜 6144 |

`from_parts(negative: bool, coefficient: u128, q: i32)` は、係数 × 10<sup>q</sup> に符号を付けて丸めます。`negative` が真なら負です。`coefficient(x)` と `exponent(x)` の戻り値はそれぞれ `Option<u128>` と `Option<i32>` です。非有限値では `None` です。

- `quantize(x,q)` は格納する指数を指定します。`quantize_round(x,-2,mode)` は小数第2位までに丸めます。表の範囲外の指数、無限大、指定した指数では係数が収まらない結果には NaN と `INVALID` が返ります。この関数ではアンダーフローのフラグは立ちません。
- `scaleb(x,n: i32)` は x を 10ⁿ 倍します。`frexp10(x)` は有限の非ゼロ値を、0.1 ≤ |m| < 1 かつ x = m × 10ᵉ を満たす `(m,e)` に分解します。
- `normalize(x)` は指数の上限まで末尾のゼロを取り除き、ゼロは指数 0 にします。`canonicalize(x)` は指数を保持して再符号化し、範囲外の BID 係数はゼロにします。`d64::ZERO` は指数 0、ビット列がすべてゼロの `d64` は指数 −398 です。
- 正確な結果を表すとき、加減算では両入力の小さい方の指数、乗算では指数の和、除算では差を優先します。平方根では指数を半分にして負の無限大方向に丸めます。`hypot` と有限値の余りは両入力の小さい方の指数を優先します。

## 送信用データとクライアント API

フィールドは[形式一覧](../README.ja.md)の格納型をリトルエンディアンで並べたものです。`f80` と `f128` はどちらも16バイトです。JavaScript ではビット列を `BigInt` で扱います。入力は最大20,000文字の十進文字列で、符号、小数点、指数表記、`Infinity`、`Inf`、`NaN`、`sNaN` を使えます。

```python
import rattle_float as rf

a, status = rf.encode_status("0.1", "d128")
b, converted = rf.convert(a, "d128", "f128", rf.NEAREST_EVEN)
assert status == 0 and converted == rf.INEXACT
p = rf.ALL_FORMATS["f128"]
assert p.from_wire(p.wire(b)) == b
print(p.literal(b), rf.decode(b, "f128"), rf.exact(b, "f128"))
```

```js
const rf = require("./float.js");
const a = rf.encode("0.1", "d128");
const b = rf.convert(a.bits, "d128", "f128", rf.rounding.NEAREST_EVEN);
const bytes = rf.wire(b.bits, "f128");
console.log(rf.fromWire(bytes, "f128") === b.bits, b.flags === rf.flags.INEXACT);
```

Python の `encode` はビット列のみ、JavaScript の `encode` と `convert` は `{bits, flags}` を返します。`decode` は正規の符号化の有限値を最近接・偶数丸めで復元できる十進表記を返します。`exact` は全桁を返します。JavaScript の `difference(text,bits,format)` は「格納値 − 入力値」を有効数字6桁で表示します。非有限値や処理上限を超える極端な入力では `null` です。

### デモの命令

[IDL](../demo.json) の各命令には署名する読み取り専用の viewer が必要です。先頭の1バイトが命令番号で、後ろに引数が続きます。0〜11 が単精度、16〜27 が倍精度で、順に加算、減算、乗算、除算、平方根、比較、符号付き整数入力、同出力、軌道、符号なし整数入力、同出力、単精度と倍精度の変換です。整数出力に失敗するとエラー 6000 です。

軌道の番号は 8（`f32`）、24（`f64`）、32（`f16`）、33（`bf16`）、34（`f80`）、35（`f128`）、36（`e4m3fn`）、37（`e5m2`）、38（`d32`）、39（`d64`）、40（`d128`）です。初期値は `ONE` と `ZERO` で、x、y の順に送ります。

格納型が64ビット以下のとき、ログの5語は次の x、次の y、投影後の x、投影後の y、衝突判定です。128ビット格納では最初のログで次の x と y をそれぞれ下位・上位の順に出し、5語目が衝突判定です。次のログは投影後の x と y、最後の1語はゼロです。

本ライブラリは IEEE 754 の演算の一部に対応します。任意精度、汎用の超越関数、オンチェーンでの文字列パース、例外トラップ、グローバルな浮動小数点環境は対象外です。

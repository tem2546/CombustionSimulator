# 初期状態比較の計算式・資料対応

この文書は初期状態比較機能を説明します。時間履歴の式は `TRANSIENT_JA.md` を参照してください。

## 1. 燃焼・ノズル

混合比を `Rof = mox / mf`、理論特性排気速度を `c*th`、効率を `η` とします。

$$
\dot m_f=\frac{\dot m_{ox}}{R_{of}},\qquad
\dot m_p=\dot m_{ox}\left(1+\frac{1}{R_{of}}\right),\qquad
c^*_{eff}=\eta_{c^*}c^*_{th}.
$$

$$
P_c A_t=c^*_{eff}\dot m_p,\qquad
F=C_F P_c A_t=C_F c^*_{eff}\dot m_p.
$$

資料1 pp.6,9,10,14、資料3 pp.5,17,19,23,24に対応。ηは1回だけ掛けます。既に実効c*を得ている場合は、その値をc*に入力してη=1としてください。

最適膨張 `Pe=Pa`、比熱比固定の理想ノズルとして、圧力差項がゼロとなる推力係数を使用します。

$$
C_F=\sqrt{
\frac{2\gamma^2}{\gamma-1}
\left(\frac{2}{\gamma+1}\right)^{\frac{\gamma+1}{\gamma-1}}
\left[1-\left(\frac{P_a}{P_c}\right)^{\frac{\gamma-1}{\gamma}}\right]
}.
$$

資料1 p.6、資料3 p.15に対応。一般の推力式は `F = mdot Ve + (Pe − Pa) Ae` です。本プログラムはこのうち最適膨張の場合に範囲を限定しています。

チョーク条件：

$$
\frac{P_a}{P_c}\leq
\left(\frac{2}{\gamma+1}\right)^{\frac{\gamma}{\gamma-1}}.
$$

圧力はすべて絶対圧です。周囲圧は正の値を対象とします。真空境界のノズル設計には対応しません。

## 2. 流量・径の比較

$$
\dot m_{p,req}=\frac{F_{req}}{C_F c^*_{eff}},\qquad
\dot m_{ox,req}=\frac{\dot m_{p,req}}{1+1/R_{of}}.
$$

$$
D_t=\sqrt{\frac{4c^*_{eff}\dot m_p}{\pi P_c}}.
$$

コード内部では、この式のPcをPa、Dtをmとして計算し、画面にはMPaとmmで表示します。

比較する2つの余裕は以下です。

$$
\Delta\dot m_{ox}=\dot m_{ox}-\dot m_{ox,req},\qquad
\Delta D_t=D_t-D_{t,min}.
$$

$$
R_m=\frac{\dot m_{ox}}{\dot m_{ox,req}},\qquad
R_D=\frac{D_t}{D_{t,min}}.
$$

両方の余裕が正なら初期条件に余裕があります。等号は余裕なしの境界です。数値誤差として、余裕を入力流量または最小径で無次元化した値が−1e−9以上なら境界を許容し、1e−5未満を「境界」と表示します。これは計算の丸め許容であり、製造公差や設計安全率ではありません。

3D面の最小径境界は、径式を酸化剤流量について解いた次式です。

$$
\dot m_{ox,D}=\frac{P_c\pi D_{t,min}^2}
{4c^*_{eff}(1+1/R_{of})}.
$$

したがって3D面の成立領域は、探索圧力内で

$$
\max\left(\dot m_{ox,req},\dot m_{ox,D}\right)
\leq\dot m_{ox}\leq\dot m_{ox,available}(P_c)
$$

を満たす部分です。指定された供給能力の全量を使用した候補点は、上限曲線 `mox,available(Pc)` 上にあります。

## 3. 供給系

資料1 p.11、資料3 pp.18,19,29に対応。

$$
\dot m_{ox}=C_d A_o\sqrt{2\rho_{ox}(P_t-P_c)}.
$$

基準点の値で校正すると、Cd・Ao・ρを固定して

$$
\dot m_{ox}(P_c)=\dot m_{ox,ref}
\sqrt{\frac{P_t-P_c}{P_t-P_{c,ref}}}.
$$

初期流量の資料例：

$$
0.333\times\frac{\pi(0.003)^2}{4}
\sqrt{2\times852.2\times(4.1-2.0)\times10^6}
=0.14082249495\ \mathrm{kg/s}.
$$

この値を7入力の初期値としています。別の基準点の流量を入力する場合は「流量基準Pc」も合わせます。

## 4. 圧力探索

探索下限は `max(Pc,min, チョーク条件のPc下限×(1+1e−8))`、上限は `min(構造Pc上限, Pt×指定Pc/Pt上限)` です。下限が上限以上の場合は入力エラーです。

4001点の圧力評価と、制約余裕の符号が変わる区間の二分法55回で成立区間を求めます。固定物性・差圧モデルでは、初期推力の二乗は以下に比例します。

$$
h(P_c)=(P_t-P_c)\left[1-\left(\frac{P_a}{P_c}\right)^a\right],\quad
a=\frac{\gamma-1}{\gamma}.
$$

$$
h'(P_c)=-1+\left(\frac{P_a}{P_c}\right)^a
\left[1+a\frac{P_t-P_c}{P_c}\right].
$$

この内部最大点が探索範囲内にある場合は、最大点も評価点・区間分割点に追加します。接線的に推力条件へ接する場合や、狭い成立区間に対応するためです。一定流量モデルではCFはPcに対して増加します。両供給モデルとも計算径はPcに対して減少します。

自動選択は成立する最大Pcを選びます。成立解がない場合は、2つの無次元余裕の小さい方が最大となる走査点を**診断用**に示し、FAILとします。

## 5. 力積・平均推力

資料1 p.15に対応。

$$
I=\int_0^{t_b}F(t)\,dt,\qquad
F_{avg}=\frac{I}{t_b}.
$$

本プログラムはF(t)を計算しません。`F初期 × tb` は「初期推力が燃焼終了まで一定」という仮定の参考値としてのみ示します。これをブローダウン時の予測力積とは呼びません。

## 6. 参考資料の扱い

ユーザー提供の次の資料に沿って作成しました。ページはPDFの1ページ目からの番号です。

- SUBARU講習会資料1_基礎編_第2.0版(1).pdf：pp.6–15。
- SUBARU講習会資料2_CEA編_第2.0版.pdf：pp.3–7, 13–16, 26–27, 31–32。O/F・Pcに対応するc*・γの取得という役割を反映。CEA自体は本コードに含まれません。
- SUBARU講習会資料3_燃焼器・供給系編_第2.0版 (1).pdf：pp.3–7, 11–25, 27, 29。

原資料には次の表記上の注意があります。

- 資料3 pp.23–24の質量流量 `0.1810 kg/m³` は、式と文脈上 `kg/s` と解釈します。
- 資料3 p.7では径不足時の戻りに「Pcを上げる」がありますが、pp.12,22,25では「下げる」です。径式・供給式から各Pcを直接評価し、片方の矢印をそのまま実装していません。
- 資料3 p.25の `12.29 > 12.5` は図中でも不合格と示されています。コードでは数値の大小を正しく比較します。
- 資料2 p.27のIspの説明に単位の不整合があります。CEAで速度単位m/sとして得られた値は、そのまま秒ではありません。本プログラムはこのIsp欄を使用しません。

独立確認に用いたNASA一次資料：

- [NASA Glenn: Rocket Thrust Equation](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/rocket-thrust-equation/)：スロートのチョーク、出口状態、圧力推力項。
- [NASA Glenn: Introduction to CEARUN](https://cearun.grc.nasa.gov/intro.html)：燃焼後の等エントロピー膨張、平衡・凍結仮定、c*等のロケット性能出力。

確認日：2026年10月15日。NASAのページ内容を再配布せず、計算の前提を確認する補助として参照しました。

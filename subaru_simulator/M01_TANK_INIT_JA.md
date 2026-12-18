# M01 純N₂O気液平衡による初期状態（Python版）

設計資料「燃焼シミュレータV2 SE向け設計資料 v1.3確認稿」M01（p.8〜10）と、関連するD01・D02判定の実装です。

- 本体：`python/n2o_tank_init.py`
- 試験：`python/test_n2o_tank_init.py`（`python -m unittest test_n2o_tank_init`）
- 物性：CoolProp（`pip install CoolProp`、流体名 `NitrousOxide`）

## 計算式（内部単位SI、圧力は絶対圧）

| 式 | 出力コード名 |
|---|---|
| P_abs = P_gauge + P_a（ゲージ圧入力時のみ） | `absolute_pressure_pa` |
| T₀ = T_sat(P_t0) | `initial_tank_temperature_k` |
| m_l0 = ρ_l(T₀) α_l V | `initial_liquid_mass_kg` |
| m_g0 = ρ_g(T₀)(1−α_l) V | `initial_vapor_mass_kg` |
| M₀ = m_l0 + m_g0 | `initial_tank_mass_kg` |
| U₀ = m_l0 u_l(T₀) + m_g0 u_g(T₀) | `initial_tank_internal_energy_j` |

## 使い方

```python
from n2o_tank_init import TankInitInputs, initialize_tank
s = initialize_tank(TankInitInputs(tank_volume_m3=1e-3, initial_liquid_volume_fraction=0.8,
                                   initial_tank_pressure_pa=4.1e6))   # 絶対圧
# ゲージ圧の場合は gauge_pressure_pa=4.0e6 を代わりに指定（外気圧 101325 Pa を加算）
print(s.initial_tank_temperature_k, s.initial_tank_mass_kg)
```

コマンドライン：`python n2o_tank_init.py --volume-m3 0.001 --liquid-fraction 0.8 --pressure-pa 4.1e6`（JSON出力）

## 判定

- D01（`TankInputError`）：有限値、V>0、0<α_l<1、P_a≥0、絶対圧・ゲージ圧のどちらか一方のみ、P_t0>P_a、P_t0が飽和物性の有効域（三重点圧〜臨界圧 7.245 MPa）内。
- D02（`TankInitializationError`）：物性取得の成功、有限値、T₀>0、ρ_l>ρ_g>0、m_l0>0・m_g0>0、m_l0/ρ_l + m_g0/ρ_g = V（相対許容誤差 1e-9、値は要確定）。

## 未確定事項・注意

- 物性取得方法と有効域は資料上「要確定」。物性は関数 `n2o_saturated_state(P)`（CoolProp）で取得し、`initialize_tank(..., saturated_state=...)` で別の関数に差し替え可能（絶対圧[Pa]を受け取り `SaturatedState` を返すこと）。有効域判定（D01）は常にCoolPropの三重点圧〜臨界圧を使用。両相とも同じ物性モデル・エネルギー基準（CoolPropの既定基準）を使用。
- 内部エネルギーの絶対値は基準状態に依存するため、比較は差分（ΔU）で行うこと。
- `subaru_transient_core.py` で `tank_model='thermo'` を選ぶとM01を使用します（酸化剤量 = m_l0、オリフィス密度 = ρ_l(T₀)）。詳細は `TRANSIENT_JA.md` の「タンクモデル」を参照。タンク圧の時間変化は線形履歴のままです。

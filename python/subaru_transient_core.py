"""Quasi-steady single-port burn history following SUBARU lectures 4 and 5.
Tank pressure is a prescribed linear history, not a thermodynamic tank model.
With tank_model='thermo' the initial oxidizer state comes from M01 (pure N2O
vapor-liquid equilibrium, n2o_tank_init.py); the pressure history stays linear.
"""
from dataclasses import dataclass, asdict, fields, replace
from pathlib import Path
from functools import lru_cache
import csv
import json
import math
import numpy as np


@dataclass
class BurnInputs:
    tank_initial_MPa: float = 4.1
    tank_final_MPa: float = 2.6
    planned_time_s: float = 3.0
    time_step_s: float = 0.01
    oxidizer_load_cc: float = 440.0
    oxidizer_density_kg_m3: float = 852.2
    tank_model: str = 'approx'                      # approx: load x fixed density; thermo: M01 saturated N2O
    tank_volume_cc: float = 550.0                   # thermo only: tank internal volume V
    initial_liquid_volume_fraction: float = 0.8     # thermo only: alpha_l
    orifice_mm: float = 3.0
    discharge_coefficient: float = 0.333
    fuel_density_kg_m3: float = 1190.0
    fuel_length_mm: float = 247.0
    port_initial_mm: float = 35.0
    fuel_outer_mm: float = 41.0
    regression_a: float = 1.31e-4
    regression_n: float = 0.34
    throat_initial_mm: float = 12.75
    exit_mm: float = 22.0
    nozzle_half_angle_deg: float = 15.0
    erosion_radial_mm_s: float = 0.0
    dead_volume_cc: float = 0.0
    ambient_MPa: float = 0.1013
    cstar_theory_m_s: float = 1555.0
    gamma: float = 1.140
    eta_cstar: float = 0.8
    lstar_min_m: float = 2.0
    target_impulse_Ns: float = 745.0
    target_average_N: float = 245.0
    pc_min_MPa: float = 1.5
    sliver_min_percent: float = 30.0
    duration_mode: str = 'scheduled'  # scheduled or match_inventory
    cea_csv: str = ''
    eta_curve_csv: str = ''


def validate(b):
    zero_ok={'erosion_radial_mm_s','dead_volume_cc','nozzle_half_angle_deg','sliver_min_percent'}
    if b.tank_model not in ('approx','thermo'):
        raise ValueError('Unknown tank_model')
    # Inputs of the tank model that is not selected are not required (design doc Fig. 1).
    unused={'tank_volume_cc','initial_liquid_volume_fraction'} if b.tank_model=='approx' else {'oxidizer_load_cc','oxidizer_density_kg_m3'}
    for f in fields(b):
        v=getattr(b,f.name)
        if isinstance(v,str) or f.name in unused: continue
        if isinstance(v,bool) or not isinstance(v,(float,int,np.number)) or not math.isfinite(v):
            raise ValueError(f'{f.name}: finite numeric value required')
        if v<0 or (v==0 and f.name not in zero_ok):
            raise ValueError(f'{f.name}: positive value required')
    if not b.ambient_MPa < b.tank_final_MPa <= b.tank_initial_MPa:
        raise ValueError('周囲圧 < 最終タンク圧 <= 初期タンク圧 が必要です（絶対圧）')
    if not b.port_initial_mm < b.fuel_outer_mm:
        raise ValueError('初期ポート径は燃料外径未満にしてください')
    if not b.exit_mm>b.throat_initial_mm:
        raise ValueError('ノズル出口径はスロート径より大きい値が必要です')
    if not (0<b.eta_cstar<=1 and 0<b.discharge_coefficient<=1 and 1<b.gamma<=2):
        raise ValueError('eta・Cdは(0,1]、gammaは(1,2]が必要です')
    if not 0<b.regression_n<=1 or b.nozzle_half_angle_deg>=90 or b.sliver_min_percent>=100:
        raise ValueError('後退指数は(0,1]、半頂角は90度未満、残存率基準は100%未満です')
    if b.duration_mode not in ('scheduled','match_inventory'):
        raise ValueError('Unknown duration_mode')
    if b.planned_time_s/b.time_step_s>100000:
        raise ValueError('時間刻みが細かすぎます（最大100000区間）')


def _read_numeric_csv(path,required):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not set(required)<=set(reader.fieldnames):
            raise ValueError('CSV columns required: '+', '.join(required))
        rows=[{k:float(row[k]) for k in required} for row in reader if any(row.values())]
    if not rows or any(not math.isfinite(v) for row in rows for v in row.values()):
        raise ValueError('CSVに有限の数値データがありません')
    return rows


class BurnModel:
    def __init__(self,b):
        validate(b)
        self.b=b
        self.tank=None
        if b.tank_model=='thermo':
            # M01: initial state from pure-N2O vapor-liquid equilibrium (imported only when selected).
            from n2o_tank_init import TankInitInputs,TankInitializationError,initialize_tank
            try:
                self.tank=initialize_tank(TankInitInputs(
                    tank_volume_m3=b.tank_volume_cc*1e-6,
                    initial_liquid_volume_fraction=b.initial_liquid_volume_fraction,
                    initial_tank_pressure_pa=b.tank_initial_MPa*1e6,
                    ambient_pressure_pa=b.ambient_MPa*1e6))
            except TankInitializationError as exc:
                raise ValueError(f'M01 初期状態を確立できません: {exc}') from exc
            # Only liquid leaves through the orifice; the run ends when it is gone (D08).
            self.oxidizer_density=self.tank.liquid_density_kg_m3
            self.mox_total=self.tank.initial_liquid_mass_kg
        else:
            self.oxidizer_density=b.oxidizer_density_kg_m3
            self.mox_total=b.oxidizer_load_cc*1e-6*b.oxidizer_density_kg_m3
        self.mfuel_total=b.fuel_density_kg_m3*math.pi/4*((b.fuel_outer_mm/1000)**2-(b.port_initial_mm/1000)**2)*(b.fuel_length_mm/1000)
        self.eta_curve=None
        if b.eta_curve_csv:
            rows=_read_numeric_csv(b.eta_curve_csv,['Lstar_m','eta_cstar'])
            rows=sorted(rows,key=lambda x:x['Lstar_m'])
            a=np.array([[x['Lstar_m'],x['eta_cstar']] for x in rows])
            if len(a)<2 or np.any(np.diff(a[:,0])<=0) or np.any(a[:,0]<=0) or np.any((a[:,1]<=0)|(a[:,1]>1)):
                raise ValueError('効率CSVは異なる正のL*が2点以上、0<eta<=1が必要です')
            self.eta_curve=a
        self.cea=None
        if b.cea_csv:
            rows=_read_numeric_csv(b.cea_csv,['pc_MPa','of_ratio','cstar_m_s','gamma'])
            pc=np.unique([r['pc_MPa'] for r in rows]); of=np.unique([r['of_ratio'] for r in rows])
            if len(pc)<2 or len(of)<2 or len(rows)!=len(pc)*len(of):
                raise ValueError('CEA CSVはPc×O/Fの完全な矩形格子（各方向2点以上）が必要です')
            values={(r['pc_MPa'],r['of_ratio']):(r['cstar_m_s'],r['gamma']) for r in rows}
            if len(values)!=len(rows): raise ValueError('CEA CSVに重複があります')
            try: grid=np.array([[values[(x,y)] for y in of] for x in pc])
            except KeyError as exc: raise ValueError('CEA格子に欠落があります') from exc
            if np.any(pc<=0) or np.any(of<=0) or np.any(grid[:,:,0]<=0) or np.any((grid[:,:,1]<=1)|(grid[:,:,1]>2)):
                raise ValueError('CEA CSVの物性値が範囲外です')
            self.cea=(pc,of,grid)

    def thermo(self,pc,of,strict=False):
        if self.cea is None: return self.b.cstar_theory_m_s,self.b.gamma
        xs,ys,z=self.cea
        if strict and (pc<xs[0]-1e-9 or pc>xs[-1]+1e-9 or of<ys[0]-1e-9 or of>ys[-1]+1e-9):
            raise ValueError(f'CEA表の範囲外です: Pc={pc:.6g} MPa, O/F={of:.6g}。表を拡張してください')
        # Clipping is allowed only for trial values while bracketing; the accepted root is checked.
        x=float(np.clip(pc,xs[0],xs[-1])); y=float(np.clip(of,ys[0],ys[-1]))
        i=min(max(int(np.searchsorted(xs,x)-1),0),len(xs)-2)
        j=min(max(int(np.searchsorted(ys,y)-1),0),len(ys)-2)
        u=(x-xs[i])/(xs[i+1]-xs[i]); v=(y-ys[j])/(ys[j+1]-ys[j])
        val=(1-u)*(1-v)*z[i,j]+u*(1-v)*z[i+1,j]+(1-u)*v*z[i,j+1]+u*v*z[i+1,j+1]
        return float(val[0]),float(val[1])

    def state(self,t,y,duration,strict=True):
        b=self.b
        pt=b.tank_initial_MPa+(b.tank_final_MPa-b.tank_initial_MPa)*min(max(t/duration,0),1)
        # Geometry is tied to consumed fuel mass, enforcing exact mass/port-volume agreement.
        mf=min(max(float(y[1]),0),self.mfuel_total)
        port=math.sqrt((b.port_initial_mm/1000)**2+4*mf/(math.pi*b.fuel_density_kg_m3*(b.fuel_length_mm/1000)))
        dt=(b.throat_initial_mm+2*b.erosion_radial_mm_s*t)/1000
        if dt>=b.exit_mm/1000: raise ValueError('侵食によりスロート径が出口径以上になりました')
        at=math.pi*dt*dt/4; ap=math.pi*port*port/4
        volume=ap*b.fuel_length_mm/1000+b.dead_volume_cc*1e-6
        lstar=volume/at
        eta=b.eta_cstar
        if self.eta_curve is not None:
            a=self.eta_curve
            if strict and not a[0,0]-1e-10<=lstar<=a[-1,0]+1e-10:
                raise ValueError(f'L*={lstar:.6g} m は効率CSVの範囲外です。外挿はしません')
            eta=float(np.interp(lstar,a[:,0],a[:,1]))
        coeff=b.discharge_coefficient*math.pi*(b.orifice_mm/1000)**2/4*math.sqrt(2*self.oxidizer_density*1e6)
        def rates(pc):
            ox=coeff*math.sqrt(max(pt-pc,0))
            flux=ox/ap
            rdot=b.regression_a*flux**b.regression_n
            fuel=b.fuel_density_kg_m3*math.pi*port*(b.fuel_length_mm/1000)*rdot
            of=ox/fuel if fuel>0 else 0
            c,g=self.thermo(pc,of)
            return ox,fuel,of,c,g,rdot,flux
        lo,hi=0.,pt
        for _ in range(48):
            pc=(lo+hi)/2; ox,fuel,of,c,g,rdot,flux=rates(pc)
            residual=eta*c*(ox+fuel)/(at*1e6)-pc
            if residual>0: lo=pc
            else: hi=pc
        pc=(lo+hi)/2; ox,fuel,of,c,g,rdot,flux=rates(pc)
        c,g=self.thermo(pc,of,strict=strict)
        residual=eta*c*(ox+fuel)/(at*1e6)-pc
        if abs(residual)>max(1e-8,pc*1e-7): raise ValueError('燃焼室圧力のつり合いが収束しません')
        epsilon=(b.exit_mm/1000/dt)**2
        me,pe_ratio=_exit_state(epsilon,g)
        pe=pc*pe_ratio
        momentum=math.sqrt(2*g*g/(g-1)*(2/(g+1))**((g+1)/(g-1))*(1-pe_ratio**((g-1)/g)))
        divergence=(1+math.cos(math.radians(b.nozzle_half_angle_deg)))/2
        pressure_cf=(pe-b.ambient_MPa)/pc*epsilon
        cf=divergence*momentum+pressure_cf
        shock_exit_pressure=pe*(1+2*g/(g+1)*(me*me-1))
        supported=pc>b.ambient_MPa and b.ambient_MPa<=shock_exit_pressure and cf>0
        thrust=cf*pc*1e6*at
        return dict(time_s=t,tank_MPa=pt,chamber_MPa=pc,exit_MPa=pe,
                    oxidizer_flow_kg_s=ox,fuel_flow_kg_s=fuel,propellant_flow_kg_s=ox+fuel,
                    oxidizer_used_kg=float(y[0]),oxidizer_remaining_kg=max(self.mox_total-float(y[0]),0),
                    fuel_used_kg=float(y[1]),fuel_remaining_kg=max(self.mfuel_total-float(y[1]),0),
                    port_mm=port*1000,throat_mm=dt*1000,regression_mm_s=rdot*1000,
                    oxidizer_flux_kg_m2_s=flux,of_ratio=of,cstar_theory_m_s=c,cstar_effective_m_s=eta*c,
                    gamma=g,eta_cstar=eta,Lstar_m=lstar,chamber_volume_cc=volume*1e6,
                    area_ratio=epsilon,exit_mach=me,CF=cf,thrust_N=thrust,
                    impulse_Ns=float(y[2]),sliver_percent=100*(1-mf/self.mfuel_total),
                    pc_balance_error_MPa=residual,supersonic_exit_supported=int(supported))


@lru_cache(maxsize=8192)
def _exit_state(epsilon,gamma):
    def area(m):
        return (2/(gamma+1)*(1+(gamma-1)/2*m*m))**((gamma+1)/(2*(gamma-1)))/m
    lo,hi=1.,4.
    while area(hi)<epsilon:
        hi*=2
        if hi>128: raise ValueError('ノズル開口比が計算範囲外です')
    for _ in range(48):
        m=(lo+hi)/2
        if area(m)<epsilon: lo=m
        else: hi=m
    m=(lo+hi)/2
    return m,(1+(gamma-1)/2*m*m)**(-gamma/(gamma-1))


def _integrate(model,duration,limit_oxidizer=True):
    b=model.b
    if duration/b.time_step_s>100000: raise ValueError('時間履歴は最大100000区間です')
    y=np.zeros(3); t=0.; rows=[]; stop='planned_end'
    def derivative(s): return np.array([s['oxidizer_flow_kg_s'],s['fuel_flow_kg_s'],s['thrust_N']])
    def advance(t,y,h,s):
        f=derivative(s)
        predictor=model.state(t+h,y+h*f,duration,strict=False)
        return y+h*(f+derivative(predictor))/2
    state=model.state(t,y,duration)
    if not state['supersonic_exit_supported']: raise ValueError('初期状態が本モデルの超音速出口条件外です')
    rows.append(state)
    for _ in range(int(math.ceil(duration/b.time_step_s))+2):
        if t>=duration-1e-12: break
        h=min(b.time_step_s,duration-t)
        next_y=advance(t,y,h,state)
        hit_ox=limit_oxidizer and next_y[0]>=model.mox_total
        hit_fuel=next_y[1]>=model.mfuel_total
        if hit_ox or hit_fuel:
            candidates=[]
            for index,cap,active,label in [(0,model.mox_total,hit_ox,'oxidizer_depleted'),(1,model.mfuel_total,hit_fuel,'fuel_burnout')]:
                if not active: continue
                a,c=0.,h
                for _ in range(32):
                    mid=(a+c)/2
                    if advance(t,y,mid,state)[index]>=cap: c=mid
                    else: a=mid
                candidates.append(((a+c)/2,index,cap,label))
            h,index,cap,stop=min(candidates)
            next_y=advance(t,y,h,state); next_y[index]=cap
        next_state=model.state(t+h,next_y,duration)
        if not next_state['supersonic_exit_supported']:
            # Reject this step; do not fabricate a subsonic/shutdown thrust history.
            stop='unsupported_nozzle_regime'
            break
        t,y,state=t+h,next_y,next_state
        rows.append(state)
        if hit_ox or hit_fuel: break
    return rows,stop


def simulate(b=None):
    b=b or BurnInputs(); model=BurnModel(b); duration=b.planned_time_s
    iterations=0
    if b.duration_mode=='match_inventory':
        # A localized depletion event provides the sign of excess demand without
        # evaluating fictitious post-depletion fuel/CEA states in long trial runs.
        def demand(d):
            rows,stop=_integrate(model,d,limit_oxidizer=True)
            last=rows[-1]
            residual=last['oxidizer_used_kg']-model.mox_total
            if stop=='oxidizer_depleted' and last['time_s']<d:
                residual=(d-last['time_s'])*last['oxidizer_flow_kg_s']
            return residual,stop
        low=max(b.time_step_s/10,duration/4); high=duration*2
        flo,_=demand(low); fhi,_=demand(high)
        for _ in range(12):
            if flo<=0: break
            low/=2; flo,_=demand(low)
        for _ in range(12):
            if fhi>=0: break
            high*=2; fhi,reason=demand(high)
            if reason!='planned_end' and fhi<0:
                raise ValueError('酸化剤を消費し切る前に燃料燃え抜け等が発生し、燃焼時間を整合できません')
        if flo>0 or fhi<0: raise ValueError('燃焼時間の質量整合を挟む区間が得られません')
        for iterations in range(1,36):
            duration=(low+high)/2; f,reason=demand(duration)
            if abs(f)<max(1e-10,model.mox_total*1e-8): break
            if f>0: high=duration
            else: low=duration
    rows,stop=_integrate(model,duration,True)
    data={k:np.array([r[k] for r in rows]) for k in rows[0]}
    last=rows[-1]; actual=last['time_s']
    if actual<=0: raise ValueError('有効な燃焼時間が得られません')
    inventory_residual=model.mox_total-last['oxidizer_used_kg']
    matched=(b.duration_mode=='match_inventory' and abs(inventory_residual)<model.mox_total*2e-7 and abs(actual-duration)<max(1e-6,duration*1e-6))
    messages=[]
    if not b.cea_csv: messages.append('c*・gammaは入力した固定値です。CEA計算・実データ補間は未使用です。')
    if not b.eta_curve_csv: messages.append('効率は一定の仮定値です。L*から効率を予測した結果ではありません。')
    if actual<duration-1e-6: messages.append('予定圧力履歴の終端より前に停止しています。最終行のPtは入力最終Ptと異なる場合があります。')
    if np.min(data['exit_MPa'])<b.ambient_MPa: messages.append('過膨張区間があります。剥離・内部衝撃波の詳細は計算していません。')
    if model.tank is not None: messages.append('酸化剤の初期状態はM01（純N₂O気液平衡、'+model.tank.property_backend+'）。充填量は初期液相質量、オリフィス密度は初期液密度で、燃焼中は一定です。タンク圧は指定線形履歴のままで、タンクの熱力学的変化（M02）は計算していません。')
    if b.duration_mode=='match_inventory' and not matched: messages.append('燃焼時間と充填量の整合が完了していません。停止理由を確認してください。')
    summary=dict(stop_reason=stop,planned_time_s=b.planned_time_s,pressure_history_duration_s=duration,
                 actual_burn_time_s=actual,duration_fit_iterations=iterations,duration_fit_matched=bool(matched),
                 oxidizer_loaded_kg=model.mox_total,oxidizer_used_kg=last['oxidizer_used_kg'],
                 oxidizer_remaining_kg=max(inventory_residual,0),fuel_initial_kg=model.mfuel_total,
                 fuel_used_kg=last['fuel_used_kg'],total_impulse_Ns=last['impulse_Ns'],
                 average_thrust_N=last['impulse_Ns']/actual,final_tank_MPa=last['tank_MPa'],
                 final_port_mm=last['port_mm'],final_sliver_percent=last['sliver_percent'],
                 min_Lstar_m=float(np.min(data['Lstar_m'])),max_Lstar_m=float(np.max(data['Lstar_m'])),
                 min_eta=float(np.min(data['eta_cstar'])),max_eta=float(np.max(data['eta_cstar'])),
                 impulse_target_met=bool(last['impulse_Ns']>=b.target_impulse_Ns),
                 average_target_met=bool(last['impulse_Ns']/actual>=b.target_average_N),
                 pc_min_met=bool(np.min(data['chamber_MPa'])>=b.pc_min_MPa),
                 Lstar_min_met=bool(np.min(data['Lstar_m'])>=b.lstar_min_m),
                 sliver_min_met=bool(last['sliver_percent']>=b.sliver_min_percent),
                 max_pc_balance_error_MPa=float(np.max(np.abs(data['pc_balance_error_MPa']))),
                 efficiency_source='supplied_Lstar_eta_curve' if b.eta_curve_csv else 'constant_assumption',
                 thermo_source='supplied_CEA_grid' if b.cea_csv else 'constant_assumption',
                 tank_model=b.tank_model,
                 tank_initial_state=model.tank.to_dict() if model.tank is not None else None,
                 endpoint_convention='Last row is the firing-side limit; shutdown transients are not modeled.',
                 messages=messages)
    return dict(inputs=asdict(b),summary=summary,data=data,
                eta_curve=model.eta_curve.tolist() if model.eta_curve is not None else [])


def report(result):
    s=result['summary']
    reasons={'planned_end':'予定時間に到達','oxidizer_depleted':'酸化剤充填量に到達',
             'fuel_burnout':'燃料燃え抜け','unsupported_nozzle_regime':'ノズル流れがモデル範囲外'}
    lines=[f"停止理由：{reasons[s['stop_reason']]}",
           f"入力予定時間 / 計算終了時間：{s['planned_time_s']:.6f} / {s['actual_burn_time_s']:.6f} s",
           f"圧力履歴の設定時間：{s['pressure_history_duration_s']:.6f} s",
           f"酸化剤消費 / 残量：{s['oxidizer_used_kg']:.6f} / {s['oxidizer_remaining_kg']:.6f} kg",
           f"燃料消費量：{s['fuel_used_kg']:.6f} kg",
           *_tank_lines(s.get('tank_initial_state')),
           f"力積 / 平均推力：{s['total_impulse_Ns']:.3f} N s / {s['average_thrust_N']:.3f} N",
           f"終了時タンク圧：{s['final_tank_MPa']:.6f} MPa",
           f"最終ポート径 / 残存率：{s['final_port_mm']:.4f} mm / {s['final_sliver_percent']:.3f} %",
           f"L*範囲：{s['min_Lstar_m']:.5f} ～ {s['max_Lstar_m']:.5f} m",
           f"eta範囲：{s['min_eta']:.5f} ～ {s['max_eta']:.5f}",
           f"効率の出典：{s['efficiency_source']}",
           f"圧力つり合い最大誤差：{s['max_pc_balance_error_MPa']:.3g} MPa",'',
           'モデル上の要求比較：']
    for key,label in [('impulse_target_met','力積'),('average_target_met','平均推力'),('pc_min_met','最低Pc'),('Lstar_min_met','最低L*'),('sliver_min_met','最小残存率')]:
        lines.append(f"  {label}：{'満たす' if s[key] else '満たさない'}")
    return '\n'.join(lines+['','仮定・注意：']+s['messages'])


def _tank_lines(tank):
    if not tank: return ['タンクモデル：近似（充填液量×密度）']
    return ['タンクモデル：熱力学（M01 純N₂O気液平衡）',
            f"  初期温度：{tank['initial_tank_temperature_k']:.3f} K ({tank['initial_tank_temperature_k']-273.15:.2f} °C)",
            f"  初期液相 / 気相 / 総質量：{tank['initial_liquid_mass_kg']:.6f} / {tank['initial_vapor_mass_kg']:.6f} / {tank['initial_tank_mass_kg']:.6f} kg",
            f"  初期液密度 / 気相密度：{tank['liquid_density_kg_m3']:.3f} / {tank['vapor_density_kg_m3']:.3f} kg/m³"]


def load_burn_case(path):
    path=Path(path).resolve(); values=json.loads(path.read_text(encoding='utf-8-sig'))
    b=BurnInputs(**values.get('burn_inputs',values))
    for key in ['cea_csv','eta_curve_csv']:
        value=getattr(b,key)
        if value and not Path(value).is_absolute(): setattr(b,key,str((path.parent/value).resolve()))
    return b


def export_burn(directory,result):
    out=Path(directory); out.mkdir(parents=True,exist_ok=True)
    values=dict(result['inputs'])
    # Make exports portable instead of leaving references to another computer's absolute paths.
    for key in ['cea_csv','eta_curve_csv']:
        if values[key]:
            import shutil
            name='used_'+key.replace('_csv','.csv')
            target=out/name
            if Path(values[key]).resolve()!=target.resolve(): shutil.copyfile(values[key],target)
            values[key]=name
    (out/'burn_case.json').write_text(json.dumps({'burn_inputs':values},ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'burn_summary.json').write_text(json.dumps(result['summary'],ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    (out/'burn_summary.txt').write_text(report(result),encoding='utf-8-sig')
    data=result['data']
    def write(name,keys):
        with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(keys);w.writerows(zip(*(data[k] for k in keys)))
    write('burn_history.csv',list(data))
    keys=['time_s','Lstar_m','eta_cstar','cstar_theory_m_s','cstar_effective_m_s','chamber_volume_cc','port_mm','throat_mm']
    with (out/'Lstar_eta_history.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(keys+['eta_source','thermo_source'])
        for row in zip(*(data[k] for k in keys)):
            w.writerow(list(row)+[result['summary']['efficiency_source'],result['summary']['thermo_source']])
    return out

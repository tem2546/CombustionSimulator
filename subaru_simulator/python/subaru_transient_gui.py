"""Japanese desktop time-history interface; launched from the existing simulator."""
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
import json
import numpy as np
from subaru_transient_core import BurnInputs,simulate,load_burn_case,report,validate

GROUPS={
 'タンク・時間':[
 ('tank_initial_MPa','初期タンク圧 [MPa abs]'),('tank_final_MPa','最終タンク圧 [MPa abs]'),
 ('planned_time_s','燃焼予定時間 [s]'),('time_step_s','時間刻み [s]'),
 ('oxidizer_load_cc','酸化剤充填液量 [cc]（近似）'),('oxidizer_density_kg_m3','酸化剤密度 [kg/m³]（近似）'),
 ('tank_volume_cc','タンク内容積 [cc]（熱力学）'),('initial_liquid_volume_fraction','初期液相容積割合 [-]（熱力学）'),
 ('orifice_mm','オリフィス径 [mm]'),('discharge_coefficient','流量係数 Cd [-]')],
 '燃料':[
 ('fuel_density_kg_m3','燃料密度 [kg/m³]'),('fuel_length_mm','燃料軸長 [mm]'),
 ('port_initial_mm','初期ポート径 [mm]'),('fuel_outer_mm','燃料外径 [mm]'),
 ('regression_a','後退則 a [SI単位系]'),('regression_n','後退則 n [-]'),
 ('dead_volume_cc','追加燃焼室容積 [cc]')],
 'ノズル・物性':[
 ('throat_initial_mm','初期スロート径 [mm]'),('exit_mm','ノズル出口径 [mm]'),
 ('nozzle_half_angle_deg','円錐半頂角 [deg]'),('erosion_radial_mm_s','半径侵食速度 [mm/s]'),
 ('ambient_MPa','周囲圧 [MPa abs]'),('cstar_theory_m_s','理論c* 固定値 [m/s]'),
 ('gamma','γ 固定値 [-]'),('eta_cstar','c*効率 固定値 [-]')],
 '要求':[
 ('lstar_min_m','最小L* [m]'),('target_impulse_Ns','要求力積 [N s]'),
 ('target_average_N','要求平均推力 [N]'),('pc_min_MPa','最低燃焼室圧 [MPa abs]'),
 ('sliver_min_percent','最小燃料残存率 [%]')],
}
MODE={'scheduled':'予定時間を固定','match_inventory':'充填量と最終圧から時間を整合'}
TANK={'approx':'タンク：近似（充填液量×密度）','thermo':'タンク：熱力学（M01 N₂O気液平衡）'}


class BurnApp:
    def __init__(self,window,inputs=None):
        import tkinter as tk
        from tkinter import ttk
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg,NavigationToolbar2Tk
        self.window,self.tk,self.ttk=window,tk,ttk
        self.b=inputs or BurnInputs();self.result=None;self.dirty=True;self.loading=False
        window.title('SUBARU | 時刻歴・酸化剤消費・L*とc*効率')
        window.geometry('1500x940');window.minsize(1150,780)
        top=ttk.Frame(window,padding=12);top.pack(fill='x')
        ttk.Label(top,text='燃焼時刻歴・消費量・L*とc*効率',font=('Yu Gothic UI',17,'bold')).pack(anchor='w')
        ttk.Label(top,text='単ポート・準定常モデル | タンク圧は指定線形履歴 | 効率は入力値または実験CSV | 例示設定から開始').pack(anchor='w')
        body=ttk.Panedwindow(window,orient='horizontal');body.pack(fill='both',expand=True,padx=10)
        side=ttk.Frame(body,width=365);main=ttk.Frame(body);body.add(side,weight=0);body.add(main,weight=1)
        forms=ttk.Notebook(side);forms.pack(fill='both',expand=True)
        from subaru_scroll_form import ScrollForm
        self.vars={}
        for title,items in GROUPS.items():
            panel=ScrollForm(forms);forms.add(panel,text=title);frame=panel.content
            for row,(key,label) in enumerate(items):
                ttk.Label(frame,text=label).grid(row=2*row,column=0,sticky='w',pady=(4,0))
                var=tk.StringVar(value=f'{getattr(self.b,key):.12g}');self.vars[key]=var
                ttk.Entry(frame,textvariable=var,width=31).grid(row=2*row+1,column=0,sticky='ew',pady=(0,8))
            ttk.Label(frame,text='長さはmm、計算内部はSI。\naの単位は rdot[m/s]=a G^n に対応。\n酸化剤充填液量とタンク全容積は別です。',wraplength=310).grid(row=2*len(items),column=0,sticky='w',pady=10)
        self.mode=tk.StringVar(value=MODE[self.b.duration_mode])
        self.tank_mode=tk.StringVar(value=TANK[self.b.tank_model])
        self.cea_path=tk.StringVar(value=self.b.cea_csv);self.eta_path=tk.StringVar(value=self.b.eta_curve_csv)
        controls=ttk.Frame(side,padding=5);controls.pack(fill='x')
        ttk.Combobox(controls,textvariable=self.mode,values=list(MODE.values()),state='readonly').pack(fill='x',pady=3)
        ttk.Combobox(controls,textvariable=self.tank_mode,values=list(TANK.values()),state='readonly').pack(fill='x',pady=3)
        row=ttk.Frame(controls);row.pack(fill='x')
        ttk.Button(row,text='CEA CSVを選択',command=lambda:self.choose_csv('cea')).pack(side='left',expand=True,fill='x')
        ttk.Button(row,text='L*–効率CSVを選択',command=lambda:self.choose_csv('eta')).pack(side='left',expand=True,fill='x')
        self.source_label=ttk.Label(controls,text='',wraplength=340);self.source_label.pack(fill='x',pady=3)
        ttk.Button(controls,text='計算・表とグラフを更新',command=self.calculate).pack(fill='x',pady=3)
        row=ttk.Frame(controls);row.pack(fill='x')
        ttk.Button(row,text='条件を開く',command=self.open_case).pack(side='left',expand=True,fill='x')
        ttk.Button(row,text='条件を保存',command=self.save_case).pack(side='left',expand=True,fill='x')
        ttk.Button(row,text='例示設定へ戻す',command=self.reset).pack(side='left',expand=True,fill='x')
        self.export_button=ttk.Button(controls,text='全時刻CSV・L*表・PNG・JSONを出力',command=self.export)
        self.export_button.pack(fill='x',pady=4)
        self.status=tk.StringVar(value='計算準備中');ttk.Label(main,textvariable=self.status,wraplength=1050,font=('Yu Gothic UI',10,'bold')).pack(fill='x',padx=8,pady=8)
        tabs=ttk.Notebook(main);tabs.pack(fill='both',expand=True)
        summary_frame=ttk.Frame(tabs);tabs.add(summary_frame,text='数値・要求比較')
        self.summary=tk.Text(summary_frame,wrap='word',font=('Yu Gothic UI',11),padx=15,pady=12)
        sb=ttk.Scrollbar(summary_frame,command=self.summary.yview);self.summary.configure(yscrollcommand=sb.set)
        sb.pack(side='right',fill='y');self.summary.pack(fill='both',expand=True)
        self.figures,self.canvases={},{}
        for name,label in [('burn_history','時刻歴グラフ'),('Lstar_eta','L*・効率グラフ'),('Lstar_eta_3d','L*–効率–時刻 3D')]:
            panel=ttk.Frame(tabs);tabs.add(panel,text=label)
            fig=Figure(figsize=(12,8),dpi=95);canvas=FigureCanvasTkAgg(fig,master=panel)
            toolbar=NavigationToolbar2Tk(canvas,panel,pack_toolbar=False);toolbar.update();toolbar.pack(side='bottom',fill='x')
            canvas.get_tk_widget().pack(fill='both',expand=True);self.figures[name]=fig;self.canvases[name]=canvas
        self.tables={}
        for name,label in [('all','全パラメータ時刻表'),('eta','L*・効率時刻表')]:
            frame=ttk.Frame(tabs);tabs.add(frame,text=label)
            tree=ttk.Treeview(frame,show='headings');ys=ttk.Scrollbar(frame,orient='vertical',command=tree.yview)
            xs=ttk.Scrollbar(frame,orient='horizontal',command=tree.xview)
            tree.configure(yscrollcommand=ys.set,xscrollcommand=xs.set);ys.pack(side='right',fill='y');xs.pack(side='bottom',fill='x');tree.pack(fill='both',expand=True)
            self.tables[name]=tree
        ttk.Label(window,text='表は最大2000行の表示。出力CSVには全時刻を保存します。最終行は停止直前の燃焼側の値です。',padding=8).pack(fill='x')
        for var in list(self.vars.values())+[self.mode,self.tank_mode,self.cea_path,self.eta_path]:var.trace_add('write',self.changed)
        self.calculate()

    def read_form(self):
        values={key:float(var.get()) for key,var in self.vars.items()}
        return BurnInputs(**values,duration_mode=next(k for k,v in MODE.items() if v==self.mode.get()),
                          tank_model=next(k for k,v in TANK.items() if v==self.tank_mode.get()),
                          cea_csv=self.cea_path.get(),eta_curve_csv=self.eta_path.get())

    def changed(self,*_):
        if self.loading:return
        self.dirty=True;self.export_button.configure(state='disabled')
        self.status.set('入力変更あり：再計算が必要です（表示は前回結果）')
        self.source_label.configure(text=('物性：CEA表' if self.cea_path.get() else '物性：固定入力')+' / '+('効率：L*実験曲線' if self.eta_path.get() else '効率：一定仮定'))

    def set_form(self,b):
        self.loading=True
        try:
            for key,var in self.vars.items():var.set(f'{getattr(b,key):.12g}')
            self.mode.set(MODE[b.duration_mode]);self.tank_mode.set(TANK[b.tank_model]);self.cea_path.set(b.cea_csv);self.eta_path.set(b.eta_curve_csv)
        finally:self.loading=False
        self.changed()

    def calculate(self):
        from tkinter import messagebox
        from subaru_transient_plots import VIEWS
        try:
            self.status.set('計算中…');self.window.update_idletasks()
            b=self.read_form();result=simulate(b)
            for name,fig in self.figures.items():VIEWS[name](fig,result);self.canvases[name].draw_idle()
            self.summary.configure(state='normal');self.summary.delete('1.0','end');self.summary.insert('end',report(result));self.summary.configure(state='disabled')
            d=result['data'];n=len(d['time_s']);indices=np.unique(np.linspace(0,n-1,min(n,2000),dtype=int))
            eta_keys=['time_s','Lstar_m','eta_cstar','cstar_theory_m_s','cstar_effective_m_s','port_mm','throat_mm']
            for name,tree in self.tables.items():
                tree.delete(*tree.get_children());keys=list(d) if name=='all' else eta_keys;tree['columns']=keys
                for key in keys:tree.heading(key,text=key);tree.column(key,width=142,minwidth=90,anchor='e',stretch=False)
                for i in indices:tree.insert('', 'end',values=[f'{d[key][i]:.8g}' for key in keys])
            self.b,self.result,self.dirty=b,result,False;s=result['summary']
            self.status.set(f"計算終了 {s['actual_burn_time_s']:.4f} s | 酸化剤消費 {s['oxidizer_used_kg']:.5f} kg | 力積 {s['total_impulse_Ns']:.2f} N s | {n}行")
            self.export_button.configure(state='normal')
            self.source_label.configure(text=('物性：CEA表' if b.cea_csv else '物性：固定入力')+' / '+('効率：L*実験曲線' if b.eta_curve_csv else '効率：一定仮定'))
        except Exception as exc:
            self.result=None;self.dirty=True;self.export_button.configure(state='disabled');self.status.set('計算エラー：表示中の旧結果は無効です')
            messagebox.showerror('時間履歴の入力・計算エラー',str(exc),parent=self.window)

    def choose_csv(self,kind):
        from tkinter import filedialog
        path=filedialog.askopenfilename(parent=self.window,filetypes=[('CSV','*.csv')])
        if path:(self.cea_path if kind=='cea' else self.eta_path).set(path)

    def open_case(self):
        from tkinter import filedialog,messagebox
        path=filedialog.askopenfilename(parent=self.window,filetypes=[('JSON','*.json')])
        if path:
            try:self.set_form(load_burn_case(path));self.calculate()
            except Exception as exc:messagebox.showerror('読込エラー',str(exc),parent=self.window)

    def save_case(self):
        from tkinter import filedialog,messagebox
        try:
            b=self.read_form();validate(b)
            path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.json',initialfile='burn_case.json')
            if path:
                import shutil
                values=asdict(b);path=Path(path)
                for key in ['cea_csv','eta_curve_csv']:
                    if values[key]:
                        target=path.with_name(path.stem+'_'+key.replace('_csv','.csv'))
                        if Path(values[key]).resolve()!=target.resolve():shutil.copyfile(values[key],target)
                        values[key]=target.name
                path.write_text(json.dumps({'burn_inputs':values},ensure_ascii=False,indent=2),encoding='utf-8')
        except Exception as exc:messagebox.showerror('保存エラー',str(exc),parent=self.window)

    def reset(self):self.set_form(BurnInputs());self.calculate()

    def export(self):
        from tkinter import filedialog,messagebox
        from subaru_transient_plots import export_burn_all
        if self.dirty or self.result is None:return
        dest=filedialog.askdirectory(parent=self.window,title='出力先フォルダを選択')
        if dest:
            try:
                out=Path(dest)/('subaru_burn_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
                export_burn_all(out,self.result,self.figures);messagebox.showinfo('出力完了',str(out),parent=self.window)
            except Exception as exc:messagebox.showerror('出力エラー',str(exc),parent=self.window)


def launch_burn(parent=None,inputs=None):
    import tkinter as tk
    window=tk.Toplevel(parent) if parent else tk.Tk()
    app=BurnApp(window,inputs);window._subaru_app=app
    if parent is None:window.mainloop()
    return app


if __name__=='__main__':launch_burn()

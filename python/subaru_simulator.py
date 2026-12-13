"""Launch: python subaru_simulator.py
Batch: python subaru_simulator.py --no-gui --output results [--case case.json]
"""
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path
import argparse
import json
import sys
import numpy as np
from subaru_core import (Requirements, Profile, solve, load_case, save_case,
                         export_data, report_text, pressure_limits)

REQUIREMENT_LABELS = {
    'total_impulse_Ns': 'トータルインパルス [N s]',
    'average_thrust_N': '平均推力 [N]',
    'burn_time_s': '燃焼時間 [s]',
    'required_thrust_N': '必要初期推力 [N]',
    'pc_min_MPa': '最低燃焼室圧力 [MPa・絶対圧]',
    'oxidizer_flow_kg_s': '供給可能酸化剤流量 [kg/s]',
    'throat_min_mm': '最小スロート径 [mm]',
}
PROFILE_LABELS = {
    'of_ratio':'質量混合比 O/F [-]', 'cstar_m_s':'理論 c* [m/s]',
    'eta_cstar':'c* 効率 [-]', 'gamma':'比熱比 γ [-]',
    'ambient_MPa':'周囲圧力 [MPa・絶対圧]', 'tank_MPa':'初期タンク圧 [MPa・絶対圧]',
    'flow_reference_pc_MPa':'流量の基準 Pc [MPa]',
    'structural_pc_max_MPa':'構造からの Pc 上限 [MPa]',
    'pc_tank_ratio_max':'Pc / タンク圧 上限 [-]',
    'manual_pc_MPa':'手動評価 Pc [MPa]',
}
FLOW_OPTIONS = {'pressure':'差圧補正：基準Pcでの流量', 'constant':'一定流量：各Pcで入力値を維持'}
SELECT_OPTIONS = {'auto':'自動：成立する最大Pc', 'manual':'手動：指定Pcを評価'}


def export_all(directory, r, p, result, figures=None):
    from subaru_plots import make_figures
    out = export_data(directory, r, p, result)
    figures = figures or make_figures(r, p, result)
    for name, fig in figures.items():
        fig.savefig(out/f'{name}.png', dpi=160, facecolor='white')
    return out


class SimulatorApp:
    def __init__(self, root, r=None, p=None):
        import tkinter as tk
        from tkinter import ttk
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        self.tk, self.ttk, self.root = tk, ttk, root
        self.r, self.p = r or Requirements(), p or Profile()
        self.result, self.dirty, self.suppress_trace = None, True, False
        root.title('SUBARU | 酸化剤流量・スロート径 比較シミュレーター')
        root.geometry('1460x920')
        root.minsize(1120,760)
        style = ttk.Style(root)
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        style.configure('TLabel', font=('Yu Gothic UI',10))
        style.configure('TButton', font=('Yu Gothic UI',10), padding=6)
        style.configure('Header.TLabel', font=('Yu Gothic UI',17,'bold'), foreground='#18324b')
        style.configure('Status.TLabel', font=('Yu Gothic UI',11,'bold'))
        header = ttk.Frame(root, padding=(16,10))
        header.pack(fill='x')
        ttk.Label(header,text='酸化剤流量とスロート径の成立条件',style='Header.TLabel').pack(anchor='w')
        ttk.Label(header,text='SUBARU資料に沿った初期状態モデル  |  7項目＋変更可能な資料例プロファイル  |  CEA未実行・実測値ではありません').pack(anchor='w')
        body = ttk.Panedwindow(root, orient='horizontal')
        body.pack(fill='both', expand=True, padx=12, pady=6)
        side = ttk.Frame(body, width=365)
        main = ttk.Frame(body)
        body.add(side, weight=0)
        body.add(main, weight=1)
        forms = ttk.Notebook(side)
        forms.pack(fill='both',expand=True)
        from subaru_scroll_form import ScrollForm
        basic_panel,advanced_panel=ScrollForm(forms),ScrollForm(forms)
        forms.add(basic_panel,text='7つの入力')
        forms.add(advanced_panel,text='モデル設定・仮定')
        basic,advanced=basic_panel.content,advanced_panel.content
        self.variables = {}
        for row,(key,label) in enumerate(REQUIREMENT_LABELS.items()):
            ttk.Label(basic,text=label).grid(row=row*2,column=0,sticky='w',pady=(4,0))
            var = tk.StringVar(value=f'{getattr(self.r,key):.12g}')
            ttk.Entry(basic,textvariable=var,width=29).grid(row=row*2+1,column=0,sticky='ew',pady=(0,7))
            self.variables[key]=var
        ttk.Label(basic,text='差圧補正モードでは、入力流量は\n「基準Pc」での供給流量です。\n基準Pc・タンク圧は右の設定タブ。\n\n流量は必要流量と、径は最小径と比較。\n異なる単位同士は直接比較しません。',wraplength=310).grid(row=15,column=0,sticky='w',pady=8)
        for row,(key,label) in enumerate(PROFILE_LABELS.items()):
            ttk.Label(advanced,text=label).grid(row=row,column=0,sticky='w',pady=5)
            var=tk.StringVar(value=f'{getattr(self.p,key):.12g}')
            ttk.Entry(advanced,textvariable=var,width=12).grid(row=row,column=1,sticky='ew',padx=5)
            self.variables[key]=var
        self.flow_var = tk.StringVar(value=FLOW_OPTIONS[self.p.flow_model])
        self.select_var = tk.StringVar(value=SELECT_OPTIONS[self.p.selection])
        ttk.Label(advanced,text='供給モデル').grid(row=10,column=0,sticky='w',pady=(10,3))
        ttk.Combobox(advanced,textvariable=self.flow_var,values=list(FLOW_OPTIONS.values()),state='readonly',width=31).grid(row=11,column=0,columnspan=2,sticky='ew')
        ttk.Label(advanced,text='圧力の選択').grid(row=12,column=0,sticky='w',pady=(10,3))
        ttk.Combobox(advanced,textvariable=self.select_var,values=list(SELECT_OPTIONS.values()),state='readonly',width=31).grid(row=13,column=0,columnspan=2,sticky='ew')
        ttk.Label(advanced,text='最適膨張 Pe=Pa。O/F・c*・γ・効率は固定。\nPc/Pt上限は資料例の任意制約です。\n燃焼振動や構造安全性を判定する式ではありません。',wraplength=320).grid(row=14,column=0,columnspan=2,sticky='w',pady=12)
        buttons=ttk.Frame(side,padding=(2,6))
        buttons.pack(fill='x')
        ttk.Button(buttons,text='計算・グラフ更新',command=self.calculate).pack(fill='x')
        row=ttk.Frame(buttons)
        row.pack(fill='x',pady=3)
        ttk.Button(row,text='資料例 2.0 MPa',command=lambda:self.preset(2.)).pack(side='left',expand=True,fill='x')
        ttk.Button(row,text='資料例 1.8 MPa',command=lambda:self.preset(1.8)).pack(side='left',expand=True,fill='x')
        ttk.Button(buttons,text='初期設定・自動探索に戻す',command=lambda:self.preset(None)).pack(fill='x')
        row=ttk.Frame(buttons)
        row.pack(fill='x',pady=3)
        ttk.Button(row,text='条件JSONを開く',command=self.open_case).pack(side='left',expand=True,fill='x')
        ttk.Button(row,text='条件JSONを保存',command=self.save_case).pack(side='left',expand=True,fill='x')
        self.export_button=ttk.Button(buttons,text='CSV・JSON・比較図PNGを出力',command=self.export)
        self.export_button.pack(fill='x')
        ttk.Button(buttons,text='時間履歴・酸化剤消費・L*解析を開く',command=self.open_burn).pack(fill='x',pady=4)
        self.status_var=tk.StringVar(value='計算準備中')
        self.status=ttk.Label(main,textvariable=self.status_var,style='Status.TLabel',wraplength=950)
        self.status.pack(fill='x',padx=10,pady=6)
        slider=ttk.Frame(main)
        slider.pack(fill='x',padx=10,pady=3)
        ttk.Label(slider,text='手動Pc [MPa]').pack(side='left')
        self.slider_value=tk.DoubleVar(value=self.p.manual_pc_MPa)
        self.slider=ttk.Scale(slider,from_=1.5,to=2.05,variable=self.slider_value)
        self.slider.pack(side='left',fill='x',expand=True,padx=12)
        self.slider.bind('<ButtonRelease-1>',self.slider_release)
        self.pc_label=ttk.Label(slider,text='')
        self.pc_label.pack(side='left')
        self.slider.configure(command=lambda v:self.pc_label.configure(text=f'{float(v):.4f}'))
        tabs=ttk.Notebook(main)
        tabs.pack(fill='both',expand=True)
        summary=ttk.Frame(tabs)
        tabs.add(summary,text='数値・判定')
        self.summary=tk.Text(summary,wrap='word',font=('Yu Gothic UI',11),padx=18,pady=12,background='#f6f8fb',relief='flat')
        scrollbar=ttk.Scrollbar(summary,orient='vertical',command=self.summary.yview)
        self.summary.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y')
        self.summary.pack(fill='both',expand=True)
        self.figures,self.canvases={},{}
        for name,label in [('comparison_2d','2D 比較グラフ'),('design_space_3d','3D 成立領域'),('throat_comparison_3d','3D 径比較')]:
            panel=ttk.Frame(tabs)
            tabs.add(panel,text=label)
            fig=Figure(figsize=(10,7),dpi=95)
            canvas=FigureCanvasTkAgg(fig,master=panel)
            toolbar=NavigationToolbar2Tk(canvas,panel,pack_toolbar=False)
            toolbar.update()
            toolbar.pack(side='bottom',fill='x')
            canvas.get_tk_widget().pack(side='top',fill='both',expand=True)
            self.figures[name],self.canvases[name]=fig,canvas
        ttk.Label(root,text='3D図はドラッグで回転。拡大・保存は図のツールバーを使用。緑色＝初期条件の成立領域。平均推力・力積の達成は未判定。',padding=(16,6)).pack(fill='x')
        for var in list(self.variables.values())+[self.flow_var,self.select_var]:
            var.trace_add('write',self.changed)
        self.calculate()

    def open_burn(self):
        from subaru_transient_gui import launch_burn
        launch_burn(self.root)

    def changed(self,*_):
        if not self.suppress_trace:
            self.dirty=True
            self.export_button.configure(state='disabled')
            self.status_var.set('入力変更あり：計算・グラフ更新を押してください（表示は前回結果）')

    def read_form(self):
        values={k:float(v.get()) for k,v in self.variables.items()}
        r=Requirements(**{k:values[k] for k in REQUIREMENT_LABELS})
        p=Profile(**{k:values[k] for k in PROFILE_LABELS},
                  flow_model=next(k for k,v in FLOW_OPTIONS.items() if v==self.flow_var.get()),
                  selection=next(k for k,v in SELECT_OPTIONS.items() if v==self.select_var.get()))
        return r,p

    def set_form(self,r,p):
        self.suppress_trace=True
        try:
            for k,var in self.variables.items():
                var.set(f'{getattr(r,k) if k in REQUIREMENT_LABELS else getattr(p,k):.12g}')
            self.flow_var.set(FLOW_OPTIONS[p.flow_model])
            self.select_var.set(SELECT_OPTIONS[p.selection])
        finally:
            self.suppress_trace=False
        self.changed()

    def calculate(self):
        from tkinter import messagebox
        from subaru_plots import draw_comparison,draw_design_space,draw_throat_geometry
        try:
            r,p=self.read_form()
            result=solve(r,p)
            draws=[draw_comparison,draw_design_space,draw_throat_geometry]
            for (name,fig),draw in zip(self.figures.items(),draws):
                draw(fig,r,p,result)
                self.canvases[name].draw_idle()
            self.summary.configure(state='normal')
            self.summary.delete('1.0','end')
            self.summary.insert('end',report_text(result))
            self.summary.configure(state='disabled')
            self.r,self.p,self.result,self.dirty=r,p,result,False
            lo,hi=result['pressure_interval_MPa']
            self.slider.configure(from_=lo,to=hi)
            self.slider_value.set(result['point']['pc_MPa'])
            self.pc_label.configure(text=f"{result['point']['pc_MPa']:.4f}")
            names={'PASS':'初期条件を満たす','BOUNDARY':'境界：余裕なし','FAIL':'初期条件を満たさない'}
            self.status_var.set(f"{names[result['status']]} | Pc={result['point']['pc_MPa']:.5f} MPa | 力積・平均推力の達成：未判定")
            self.status.configure(foreground={'PASS':'#16876a','BOUNDARY':'#98600c','FAIL':'#b6342d'}[result['status']])
            self.export_button.configure(state='normal')
        except Exception as exc:
            self.result=None
            self.dirty=True
            self.export_button.configure(state='disabled')
            self.status_var.set('計算エラー：表示中の旧結果は無効です')
            self.status.configure(foreground='#b6342d')
            messagebox.showerror('入力・計算エラー',str(exc))

    def slider_release(self,_=None):
        self.variables['manual_pc_MPa'].set(f'{self.slider_value.get():.10g}')
        self.select_var.set(SELECT_OPTIONS['manual'])
        self.calculate()

    def preset(self,pc):
        p=Profile()
        if pc is not None:
            p.selection,p.manual_pc_MPa='manual',pc
        self.set_form(Requirements(),p)
        self.calculate()

    def open_case(self):
        from tkinter import filedialog,messagebox
        path=filedialog.askopenfilename(filetypes=[('JSON','*.json')])
        if path:
            try:
                r,p=load_case(path)
                solve(r,p)
                self.set_form(r,p)
                self.calculate()
            except Exception as exc:
                messagebox.showerror('読み込みエラー',str(exc))

    def save_case(self):
        from tkinter import filedialog,messagebox
        try:
            r,p=self.read_form()
            solve(r,p)
            path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='subaru_case.json',filetypes=[('JSON','*.json')])
            if path:
                save_case(path,r,p)
        except Exception as exc:
            messagebox.showerror('保存エラー',str(exc))

    def export(self):
        from tkinter import filedialog,messagebox
        if self.dirty or self.result is None:
            return
        dest=filedialog.askdirectory(title='結果の出力先フォルダを選択')
        if dest:
            try:
                target=Path(dest)/('subaru_run_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
                export_all(target,self.r,self.p,self.result,self.figures)
                messagebox.showinfo('出力完了',str(target))
            except Exception as exc:
                messagebox.showerror('出力エラー',str(exc))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-gui',action='store_true')
    parser.add_argument('--transient',action='store_true',help='時間履歴・L*・効率解析を起動')
    parser.add_argument('--case',type=Path)
    parser.add_argument('--output',type=Path,default=Path('subaru_results'))
    args=parser.parse_args()
    if args.transient:
        from subaru_transient_core import BurnInputs,simulate,load_burn_case,report
        b=load_burn_case(args.case) if args.case else BurnInputs()
        if args.no_gui:
            import matplotlib
            matplotlib.use('Agg')
            from subaru_transient_plots import export_burn_all
            result=simulate(b);out=export_burn_all(args.output,result)
            print(report(result));print(f'\nExported: {out.resolve()}')
        else:
            from subaru_transient_gui import launch_burn
            launch_burn(inputs=b)
        return
    r,p=load_case(args.case) if args.case else (Requirements(),Profile())
    if args.no_gui:
        import matplotlib
        matplotlib.use('Agg')
        result=solve(r,p)
        out=export_all(args.output,r,p,result)
        print(report_text(result))
        print(f'\nExported: {out.resolve()}')
    else:
        import tkinter as tk
        root=tk.Tk()
        SimulatorApp(root,r,p)
        root.mainloop()


if __name__=='__main__':
    main()

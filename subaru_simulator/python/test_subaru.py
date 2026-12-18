"""Numerical regression, conservation, infeasibility, validation and file tests.
Run: python -m unittest -v test_subaru.py
"""
import csv
from dataclasses import replace
import json
import math
from pathlib import Path
import tempfile
import unittest
import numpy as np
from subaru_core import Requirements, Profile, solve, evaluate, export_data, load_case


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.r=Requirements()
        self.p=Profile(selection='manual',manual_pc_MPa=2.)

    def test_lecture_2mpa(self):
        s=solve(self.r,self.p)
        x=s['point']
        # Source 3 pp. 15, 19, 23-25 (rounded values in the lecture).
        self.assertAlmostEqual(x['cf'],1.419,delta=.001)
        self.assertAlmostEqual(x['propellant_kg_s'],.1810,delta=.0001)
        self.assertAlmostEqual(x['thrust_N'],337.,delta=.3)
        self.assertAlmostEqual(x['throat_mm'],12.29,delta=.02)
        self.assertEqual(s['status'],'FAIL')
        self.assertGreater(x['flow_margin_kg_s'],0)
        self.assertLess(x['diameter_margin_mm'],0)

    def test_lecture_1p8mpa(self):
        s=solve(self.r,replace(self.p,manual_pc_MPa=1.8))
        x=s['point']
        self.assertAlmostEqual(x['cf'],1.399,delta=.001)
        self.assertAlmostEqual(x['propellant_kg_s'],.1895,delta=.0001)
        self.assertAlmostEqual(x['thrust_N'],347.8,delta=.2)
        self.assertAlmostEqual(x['throat_mm'],13.26,delta=.02)
        self.assertEqual(s['status'],'PASS')

    def test_mass_and_pressure_balance(self):
        e=evaluate(self.r,self.p,np.linspace(1.5,2.05,27))
        np.testing.assert_allclose(e['oxidizer_kg_s']+e['fuel_kg_s'],e['propellant_kg_s'])
        np.testing.assert_allclose(e['oxidizer_kg_s']/e['fuel_kg_s'],self.p.of_ratio)
        area=np.pi*(e['throat_mm']/1000)**2/4
        np.testing.assert_allclose(e['pc_MPa']*1e6*area,
                                   self.p.eta_cstar*self.p.cstar_m_s*e['propellant_kg_s'])
        np.testing.assert_allclose(e['cf']*e['pc_MPa']*1e6*area,e['thrust_N'])

    def test_scaling_flow(self):
        a=evaluate(self.r,self.p,2.,.1)
        b=evaluate(self.r,self.p,2.,.4)
        self.assertAlmostEqual(float(b['throat_mm']/a['throat_mm']),2)
        self.assertAlmostEqual(float(b['thrust_N']/a['thrust_N']),4)

    def test_constant_flow_pressure_diameter_scaling(self):
        p=replace(self.p,flow_model='constant')
        a=evaluate(self.r,p,1.5)
        b=evaluate(self.r,p,2.)
        self.assertAlmostEqual(float(b['throat_mm']/a['throat_mm']),math.sqrt(1.5/2))
        self.assertEqual(float(a['oxidizer_kg_s']),float(b['oxidizer_kg_s']))

    def test_automatic_boundary_against_closed_form(self):
        p=replace(self.p,selection='auto',flow_model='constant')
        s=solve(self.r,p)
        expected=4*p.eta_cstar*p.cstar_m_s*self.r.oxidizer_flow_kg_s*(1+1/p.of_ratio)/(math.pi*(self.r.throat_min_mm/1000)**2*1e6)
        self.assertAlmostEqual(s['point']['pc_MPa'],expected,places=10)
        self.assertEqual(s['status'],'BOUNDARY')
        self.assertAlmostEqual(s['point']['throat_mm'],self.r.throat_min_mm,places=10)
        self.assertFalse(solve(self.r,replace(p,selection='manual',manual_pc_MPa=expected+1e-5))['feasible_initial_state'])

    def test_no_feasible_state_is_not_pass(self):
        s=solve(replace(self.r,oxidizer_flow_kg_s=.01),replace(self.p,selection='auto'))
        self.assertFalse(s['feasible_initial_state'])
        self.assertIsNone(s['automatic_pc_MPa'])
        self.assertEqual(s['feasible_intervals_MPa'],[])

    def test_tangent_thrust_limit_inside_pressure_range(self):
        # A single feasible peak can be narrower than a regular pressure grid.
        p=replace(self.p,selection='auto',pc_tank_ratio_max=.95)
        r=replace(self.r,pc_min_MPa=.21,throat_min_mm=.1)
        from subaru_core import _bisect
        a=(p.gamma-1)/p.gamma
        derivative=lambda pc:-1+(p.ambient_MPa/pc)**a*(1+a*(p.tank_MPa-pc)/pc)
        peak=_bisect(derivative,.21,3.895)
        peak_thrust=float(evaluate(r,p,peak)['thrust_N'])
        r=replace(r,required_thrust_N=peak_thrust)
        s=solve(r,p)
        self.assertTrue(s['feasible_initial_state'])
        self.assertEqual(s['status'],'BOUNDARY')
        self.assertAlmostEqual(s['point']['pc_MPa'],peak,places=6)

    def test_overspecified_impulse_is_reported(self):
        s=solve(self.r,self.p)
        self.assertAlmostEqual(s['performance']['impulse_residual_Ns'],10.)
        s2=solve(replace(self.r,total_impulse_Ns=735.),self.p)
        self.assertAlmostEqual(s2['performance']['impulse_residual_Ns'],0.)
        self.assertEqual(s2['point'],s['point'])
        self.assertIn('UNDETERMINED',s2['performance']['mean_impulse_achievement'])

    def test_invalid_inputs(self):
        for r,p in [(replace(self.r,burn_time_s=0),self.p),
                    (replace(self.r,oxidizer_flow_kg_s=float('nan')),self.p),
                    (self.r,replace(self.p,gamma=1)),(self.r,replace(self.p,eta_cstar=1.2)),
                    (self.r,replace(self.p,flow_reference_pc_MPa=4.2)),
                    (replace(self.r,pc_min_MPa=3),self.p),
                    (self.r,replace(self.p,manual_pc_MPa=3))]:
            with self.subTest(r=r,p=p),self.assertRaises(ValueError): solve(r,p)

    def test_export_and_case_roundtrip(self):
        s=solve(self.r,self.p)
        with tempfile.TemporaryDirectory() as directory:
            out=export_data(directory,self.r,self.p,s)
            r,p=load_case(out/'case.json')
            self.assertEqual(r,self.r)
            self.assertEqual(p,self.p)
            self.assertEqual(json.loads((out/'result.json').read_text(encoding='utf-8'))['status'],'FAIL')
            with (out/'pressure_sweep.csv').open(encoding='utf-8-sig') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),601)
            self.assertIn('feasible_initial',rows[0])
            self.assertAlmostEqual(float(rows[0]['pc_MPa']),1.5)
            self.assertEqual(int(rows[0]['feasible_initial']),1)

    def test_headless_plots_have_correct_axes(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from subaru_plots import make_figures
        s=solve(self.r,self.p)
        figures=make_figures(self.r,self.p,s)
        self.assertEqual(len(figures['comparison_2d'].axes),4)
        for name,fig in figures.items():
            with self.subTest(figure=name):
                FigureCanvasAgg(fig).draw()
        self.assertEqual(figures['design_space_3d'].axes[0].name,'3d')
        self.assertEqual(figures['throat_comparison_3d'].axes[0].name,'3d')

    def test_gui_form_parsing_without_display(self):
        # Exercise the real GUI's form callback without pretending to launch a display.
        from subaru_simulator import SimulatorApp,REQUIREMENT_LABELS,PROFILE_LABELS,FLOW_OPTIONS,SELECT_OPTIONS
        class Value:
            def __init__(self,v): self.v=v
            def get(self): return self.v
        obj=SimulatorApp.__new__(SimulatorApp)
        obj.variables={k:Value(str(getattr(self.r,k))) for k in REQUIREMENT_LABELS}
        obj.variables.update({k:Value(str(getattr(self.p,k))) for k in PROFILE_LABELS})
        obj.flow_var=Value(FLOW_OPTIONS['pressure']); obj.select_var=Value(SELECT_OPTIONS['manual'])
        r,p=obj.read_form()
        self.assertEqual(solve(r,p)['status'],'FAIL')
        obj.variables['manual_pc_MPa']=Value('1.8')
        self.assertEqual(solve(*obj.read_form())['status'],'PASS')


if __name__=='__main__':
    unittest.main()

"""Conservation, event localization, time-step convergence, calibration and output checks."""
from dataclasses import replace
from pathlib import Path
import csv,json,math,tempfile,unittest
import numpy as np
from subaru_transient_core import BurnInputs,BurnModel,simulate,export_burn,load_burn_case,_exit_state


class TransientTests(unittest.TestCase):
    def test_inventory_and_geometry_conservation(self):
        b=BurnInputs();s=simulate(b);d=s['data'];model=BurnModel(b)
        self.assertEqual(s['summary']['stop_reason'],'oxidizer_depleted')
        self.assertAlmostEqual(d['oxidizer_used_kg'][-1],.374968,places=10)
        np.testing.assert_allclose(d['oxidizer_used_kg']+d['oxidizer_remaining_kg'],model.mox_total,atol=1e-12)
        fuel_from_volume=b.fuel_density_kg_m3*math.pi/4*((d['port_mm']/1000)**2-(b.port_initial_mm/1000)**2)*(b.fuel_length_mm/1000)
        np.testing.assert_allclose(fuel_from_volume,d['fuel_used_kg'],atol=1e-12)
        self.assertTrue(np.all(np.diff(d['oxidizer_used_kg'])>0))
        self.assertTrue(np.all(d['fuel_used_kg']<=model.mfuel_total+1e-12))

    def test_pressure_balance_and_nozzle_area(self):
        b=BurnInputs();s=simulate(b);d=s['data'];at=math.pi*(d['throat_mm']/1000)**2/4
        np.testing.assert_allclose(d['chamber_MPa']*1e6*at,d['eta_cstar']*d['cstar_theory_m_s']*d['propellant_flow_kg_s'],atol=1e-9)
        m=d['exit_mach'];g=d['gamma']
        area=(2/(g+1)*(1+(g-1)/2*m*m))**((g+1)/(2*(g-1)))/m
        np.testing.assert_allclose(area,d['area_ratio'],rtol=1e-12)

    def test_scheduled_short_burn_preserves_oxidizer(self):
        s=simulate(replace(BurnInputs(),planned_time_s=.5))
        self.assertEqual(s['summary']['stop_reason'],'planned_end')
        self.assertAlmostEqual(s['summary']['actual_burn_time_s'],.5)
        self.assertAlmostEqual(s['summary']['final_tank_MPa'],2.6)
        self.assertGreater(s['summary']['oxidizer_remaining_kg'],0)

    def test_inventory_matched_duration(self):
        s=simulate(replace(BurnInputs(),duration_mode='match_inventory'))
        v=s['summary']
        self.assertTrue(v['duration_fit_matched'])
        self.assertAlmostEqual(v['final_tank_MPa'],2.6,places=6)
        self.assertLess(v['oxidizer_remaining_kg'],1e-7)
        self.assertAlmostEqual(v['actual_burn_time_s'],v['pressure_history_duration_s'],places=6)

    def test_burnout_stops_without_overconsumption(self):
        b=replace(BurnInputs(),port_initial_mm=40.8)
        s=simulate(b);v=s['summary']
        self.assertEqual(v['stop_reason'],'fuel_burnout')
        self.assertAlmostEqual(v['final_port_mm'],b.fuel_outer_mm,places=10)
        self.assertGreater(v['oxidizer_remaining_kg'],0)
        self.assertLess(v['actual_burn_time_s'],b.planned_time_s)

    def test_step_convergence(self):
        vals=[]
        for dt in [.04,.02,.01,.005]:
            s=simulate(replace(BurnInputs(),time_step_s=dt));vals.append(s['summary']['total_impulse_Ns'])
        coarse=abs(vals[0]-vals[-1]);fine=abs(vals[2]-vals[-1])
        self.assertLess(fine,coarse/5)
        self.assertLess(fine,.01)

    def test_Lstar_geometry_and_constant_eta(self):
        b=BurnInputs();s=simulate(b);d=s['data']
        np.testing.assert_allclose(d['Lstar_m'],d['port_mm']**2*(b.fuel_length_mm/1000)/d['throat_mm']**2,rtol=1e-12)
        np.testing.assert_allclose(d['eta_cstar'],.8)
        self.assertEqual(s['summary']['efficiency_source'],'constant_assumption')
        self.assertGreater(d['Lstar_m'][-1],d['Lstar_m'][0])

    def test_erosion_radius_factor_and_dead_volume(self):
        b=replace(BurnInputs(),erosion_radial_mm_s=.04,dead_volume_cc=20)
        d=simulate(b)['data']
        np.testing.assert_allclose(d['throat_mm'],b.throat_initial_mm+2*.04*d['time_s'])
        volume=math.pi*(d['port_mm']/1000)**2/4*b.fuel_length_mm/1000+20e-6
        np.testing.assert_allclose(d['Lstar_m'],volume/(math.pi*(d['throat_mm']/1000)**2/4))

    def test_eta_curve_is_supplied_not_inferred(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'calibration.csv'
            # Synthetic fixture for interpolation only; not distributed as an empirical curve.
            path.write_text('Lstar_m,eta_cstar\n1,0.72\n3,0.76\n')
            s=simulate(replace(BurnInputs(),eta_curve_csv=str(path)))
            d=s['data'];np.testing.assert_allclose(d['eta_cstar'],.7+.02*d['Lstar_m'])
            self.assertEqual(s['summary']['efficiency_source'],'supplied_Lstar_eta_curve')

    def test_CEA_grid_matches_constant_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'cea.csv'
            with path.open('w',newline='') as f:
                w=csv.writer(f);w.writerow(['pc_MPa','of_ratio','cstar_m_s','gamma'])
                for p in [.5,3]:
                    for of in [1,10]:w.writerow([p,of,1555,1.14])
            b=replace(BurnInputs(),planned_time_s=.1)
            a=simulate(b);s=simulate(replace(b,cea_csv=str(path)))
            np.testing.assert_allclose(a['data']['thrust_N'],s['data']['thrust_N'],rtol=1e-12)
            self.assertEqual(s['summary']['thermo_source'],'supplied_CEA_grid')
            # A bilinear synthetic fixture detects swapped Pc / O/F axes.
            with path.open('w',newline='') as f:
                w=csv.writer(f);w.writerow(['pc_MPa','of_ratio','cstar_m_s','gamma'])
                for p in [.5,3]:
                    for of in [1,10]:w.writerow([p,of,1400+10*p+5*of+2*p*of,1.1+.002*p+.001*of])
            model=BurnModel(replace(b,cea_csv=str(path)))
            c,g=model.thermo(1.4,6,strict=True)
            self.assertAlmostEqual(c,1460.8)
            self.assertAlmostEqual(g,1.1088)

    def test_CEA_out_of_range_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'cea.csv';path.write_text('pc_MPa,of_ratio,cstar_m_s,gamma\n.1,1,1555,1.14\n.1,10,1555,1.14\n.2,1,1555,1.14\n.2,10,1555,1.14\n')
            with self.assertRaises(ValueError):simulate(replace(BurnInputs(),cea_csv=str(path)))

    def test_invalid_inputs(self):
        for values in [dict(tank_final_MPa=5),dict(time_step_s=0),dict(regression_n=0),dict(eta_cstar=1.1),
                       dict(port_initial_mm=42),dict(oxidizer_load_cc=float('nan')),dict(exit_mm=10)]:
            with self.subTest(values=values),self.assertRaises(ValueError):simulate(replace(BurnInputs(),**values))

    def test_export_csv_and_portable_case(self):
        s=simulate(BurnInputs())
        with tempfile.TemporaryDirectory() as temp:
            out=export_burn(temp,s);b=load_burn_case(out/'burn_case.json');self.assertEqual(b,BurnInputs())
            for name in ['burn_history.csv','Lstar_eta_history.csv']:
                with (out/name).open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),len(s['data']['time_s']))
                self.assertIn('time_s',rows[0])
            summary=json.loads((out/'burn_summary.json').read_text())
            self.assertEqual(summary['efficiency_source'],'constant_assumption')

    def test_plot_generation(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from subaru_transient_plots import make_burn_figures
        figures=make_burn_figures(simulate(BurnInputs()))
        for name,fig in figures.items():
            with self.subTest(name=name):FigureCanvasAgg(fig).draw()
        self.assertEqual(len(figures['burn_history'].axes),6)

    def test_GUI_reads_time_and_pressure_values(self):
        from subaru_transient_gui import BurnApp,GROUPS,MODE
        class Value:
            def __init__(self,v):self.v=v
            def get(self):return self.v
        obj=BurnApp.__new__(BurnApp);b=BurnInputs()
        obj.vars={k:Value(str(getattr(b,k))) for items in GROUPS.values() for k,label in items}
        obj.mode=Value(MODE['scheduled']);obj.cea_path=Value('');obj.eta_path=Value('')
        self.assertEqual(obj.read_form(),b)
        obj.vars['planned_time_s']=Value('.5')
        self.assertEqual(simulate(obj.read_form())['summary']['stop_reason'],'planned_end')


if __name__=='__main__':unittest.main()

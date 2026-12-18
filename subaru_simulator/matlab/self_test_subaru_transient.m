function self_test_subaru_transient()
% Run in MATLAB. Reference numbers originate from the validated Python version.
b=subaru_transient_core('defaults');s=subaru_transient_core('run',b);d=s.data;
assert(strcmp(s.summary.stop_reason,'oxidizer_depleted'));
assert(abs(s.summary.actual_burn_time_s-2.825733295421798)<1e-7);
assert(abs(s.summary.total_impulse_Ns-734.6730725913069)<1e-5);
assert(abs(s.summary.oxidizer_used_kg-.374968)<1e-12);
volumeMass=b.fuel_density_kg_m3*pi/4*((d.port_mm/1000).^2-(b.port_initial_mm/1000)^2)*(b.fuel_length_mm/1000);
assert(max(abs(volumeMass-d.fuel_used_kg))<1e-12);
at=pi*(d.throat_mm/1000).^2/4;
assert(max(abs(d.chamber_MPa.*1e6.*at-d.eta_cstar.*d.cstar_theory_m_s.*d.propellant_flow_kg_s))<1e-9);
assert(max(abs(d.Lstar_m-d.port_mm.^2*(b.fuel_length_mm/1000)./d.throat_mm.^2))<1e-12);
bb=b;bb.planned_time_s=.5;short=subaru_transient_core('run',bb);
assert(strcmp(short.summary.stop_reason,'planned_end')&&short.summary.oxidizer_remaining_kg>0);
bb=b;bb.port_initial_mm=40.8;burnout=subaru_transient_core('run',bb);
assert(strcmp(burnout.summary.stop_reason,'fuel_burnout'));
bb=b;bb.duration_mode='match_inventory';matched=subaru_transient_core('run',bb);
assert(matched.summary.duration_fit_matched);
assert(abs(matched.summary.final_tank_MPa-2.6)<1e-6);
bb=b;bb.time_step_s=.005;fine=subaru_transient_core('run',bb);
assert(abs(fine.summary.total_impulse_Ns-s.summary.total_impulse_Ns)<.01);
out=fullfile(fileparts(mfilename('fullpath')),'matlab_transient_validation');
subaru_transient_core('export',out,s);
fprintf('SUBARU transient numerical checks passed. Comparison CSV: %s\n',fullfile(out,'burn_history.csv'));
end

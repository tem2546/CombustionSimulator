function self_test_subaru()
% Run locally in MATLAB. Writes a numerical result for Python/MATLAB comparison.
[r,p]=subaru_core('defaults'); p.selection='manual'; p.manual_pc_MPa=2;
s=subaru_core('solve',r,p); x=s.point;
assert(abs(x.cf-1.4194407315265016)<1e-10);
assert(abs(x.oxidizer_kg_s-0.14082249495125135)<1e-12);
assert(abs(x.throat_mm-12.297454686133962)<1e-9);
assert(abs(x.thrust_N-337.1844999171556)<1e-8);
assert(strcmp(s.status,'FAIL') && x.flow_margin_kg_s>0 && x.diameter_margin_mm<0);
rows=[2 x.cf x.oxidizer_kg_s x.throat_mm x.thrust_N];
p.manual_pc_MPa=1.8; s=subaru_core('solve',r,p); x=s.point;
assert(abs(x.throat_mm-13.260842335104712)<1e-9);
assert(abs(x.thrust_N-347.71047147518254)<1e-8);
assert(strcmp(s.status,'PASS'));
rows(end+1,:)=[1.8 x.cf x.oxidizer_kg_s x.throat_mm x.thrust_N];
p.selection='auto'; s=subaru_core('solve',r,p); x=s.point;
assert(strcmp(s.status,'BOUNDARY'));
assert(abs(x.pc_MPa-1.9559205860900573)<1e-9);
assert(abs(x.throat_mm-r.throat_min_mm)<1e-9);
rows(end+1,:)=[x.pc_MPa x.cf x.oxidizer_kg_s x.throat_mm x.thrust_N];
e=subaru_core('evaluate',r,p,linspace(1.5,2.05,27));
assert(max(abs(e.oxidizer_kg_s+e.fuel_kg_s-e.propellant_kg_s))<1e-12);
area=pi*(e.throat_mm/1000).^2/4;
assert(max(abs(e.pc_MPa.*1e6.*area-p.eta_cstar*p.cstar_m_s*e.propellant_kg_s))<1e-10);
rr=r; rr.oxidizer_flow_kg_s=.01; s=subaru_core('solve',rr,p);
assert(strcmp(s.status,'FAIL') && isempty(s.automatic_pc_MPa));
pp=p; pp.flow_model='constant'; s=subaru_core('solve',r,pp);
expected=4*pp.eta_cstar*pp.cstar_m_s*r.oxidizer_flow_kg_s*(1+1/pp.of_ratio)/(pi*(r.throat_min_mm/1000)^2*1e6);
assert(abs(s.point.pc_MPa-expected)<1e-9);
out=fullfile(fileparts(mfilename('fullpath')),'matlab_validation.csv');
t=array2table(rows,'VariableNames',{'pc_MPa','cf','oxidizer_kg_s','throat_mm','thrust_N'});
writetable(t,out);
fprintf('SUBARU numerical checks passed. Output: %s\n',out);
end

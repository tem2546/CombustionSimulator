function varargout=subaru_transient_core(action,varargin)
% SUBARU_TRANSIENT_CORE Single-port quasi-steady burn, lectures 4 and 5.
% b=subaru_transient_core('defaults'); s=subaru_transient_core('run',b);
% subaru_transient_core('export',folder,s); No extra toolboxes required.
switch lower(action)
    case 'defaults', varargout={defaults()};
    case 'run', varargout={simulate(varargin{1})};
    case 'report', varargout={report(varargin{1})};
    case 'export', exportData(varargin{:});
    case 'loadcase', varargout={loadCase(varargin{1})};
    otherwise, error('SUBARU:Action','Unknown action');
end
end

function b=defaults()
b=struct('tank_initial_MPa',4.1,'tank_final_MPa',2.6,'planned_time_s',3,'time_step_s',.01,...
 'oxidizer_load_cc',440,'oxidizer_density_kg_m3',852.2,'orifice_mm',3,'discharge_coefficient',.333,...
 'fuel_density_kg_m3',1190,'fuel_length_mm',247,'port_initial_mm',35,'fuel_outer_mm',41,...
 'regression_a',1.31e-4,'regression_n',.34,'throat_initial_mm',12.75,'exit_mm',22,...
 'nozzle_half_angle_deg',15,'erosion_radial_mm_s',0,'dead_volume_cc',0,'ambient_MPa',.1013,...
 'cstar_theory_m_s',1555,'gamma',1.140,'eta_cstar',.8,'lstar_min_m',2,...
 'target_impulse_Ns',745,'target_average_N',245,'pc_min_MPa',1.5,'sliver_min_percent',30,...
 'duration_mode','scheduled','cea_csv','','eta_curve_csv','');
end

function model=prepare(b)
names=fieldnames(b);zeroOK={'erosion_radial_mm_s','dead_volume_cc','nozzle_half_angle_deg','sliver_min_percent'};
for i=1:numel(names)
 v=b.(names{i});if ischar(v)||isstring(v),continue;end
 assert(isnumeric(v)&&isscalar(v)&&isfinite(v)&&v>=0,'%s は有限の数値が必要です',names{i});
 assert(v>0||ismember(names{i},zeroOK),'%s は正の値が必要です',names{i});
end
assert(b.ambient_MPa<b.tank_final_MPa&&b.tank_final_MPa<=b.tank_initial_MPa,'周囲圧 < 最終タンク圧 <= 初期タンク圧が必要です');
assert(b.port_initial_mm<b.fuel_outer_mm,'初期ポート径は燃料外径未満が必要です');
assert(b.exit_mm>b.throat_initial_mm,'出口径はスロート径より大きい値が必要です');
assert(b.eta_cstar<=1&&b.discharge_coefficient<=1&&b.gamma>1&&b.gamma<=2,'eta・Cd・gammaの範囲外です');
assert(b.regression_n<=1&&b.nozzle_half_angle_deg<90&&b.sliver_min_percent<100,'後退指数・半頂角・残存率の範囲外です');
assert(any(strcmp(b.duration_mode,{'scheduled','match_inventory'})),'Unknown duration mode');
assert(b.planned_time_s/b.time_step_s<=100000,'最大100000区間です');
model=struct('b',b,'mox',b.oxidizer_load_cc*1e-6*b.oxidizer_density_kg_m3,...
 'mfuel',b.fuel_density_kg_m3*pi/4*((b.fuel_outer_mm/1000)^2-(b.port_initial_mm/1000)^2)*(b.fuel_length_mm/1000),...
 'eta',[],'cea',[]);
if ~isempty(b.eta_curve_csv)
 t=readNumeric(b.eta_curve_csv,{'Lstar_m','eta_cstar'});a=sortrows([t.Lstar_m t.eta_cstar],1);
 assert(size(a,1)>=2&&all(diff(a(:,1))>0)&&all(a(:,1)>0)&&all(a(:,2)>0&a(:,2)<=1),'効率CSVの範囲・点数が不正です');
 model.eta=a;
end
if ~isempty(b.cea_csv)
 t=readNumeric(b.cea_csv,{'pc_MPa','of_ratio','cstar_m_s','gamma'});
 xs=unique(t.pc_MPa);ys=unique(t.of_ratio);
 assert(numel(xs)>=2&&numel(ys)>=2&&height(t)==numel(xs)*numel(ys),'CEA CSVには完全な矩形格子が必要です');
 c=nan(numel(xs),numel(ys));g=c;
 for i=1:height(t)
  ix=find(xs==t.pc_MPa(i));iy=find(ys==t.of_ratio(i));
  assert(isnan(c(ix,iy)),'CEA CSVに重複があります');c(ix,iy)=t.cstar_m_s(i);g(ix,iy)=t.gamma(i);
 end
 assert(all(isfinite(c(:)))&&all(xs>0)&&all(ys>0)&&all(c(:)>0)&&all(g(:)>1&g(:)<=2),'CEA格子に欠落または不正な値があります');
 model.cea=struct('pc',xs,'of',ys,'c',c,'g',g);
end
end

function t=readNumeric(path,required)
t=readtable(path,'VariableNamingRule','preserve');
assert(all(ismember(required,t.Properties.VariableNames)),'CSVの列名が一致しません');
assert(height(t)>0,'CSVに数値データがありません');
for i=1:numel(required)
 v=t.(required{i});assert(isnumeric(v)&&all(isfinite(v)),'CSVには有限の数値が必要です');
end
end

function [c,g]=thermo(model,pc,of,strict)
if isempty(model.cea),c=model.b.cstar_theory_m_s;g=model.b.gamma;return;end
a=model.cea;
if strict
 assert(pc>=a.pc(1)-1e-9&&pc<=a.pc(end)+1e-9&&of>=a.of(1)-1e-9&&of<=a.of(end)+1e-9,...
  'CEA表の範囲外: Pc=%.6g MPa, O/F=%.6g。表を拡張してください',pc,of);
end
pc=min(max(pc,a.pc(1)),a.pc(end));of=min(max(of,a.of(1)),a.of(end));
c=interp2(a.of,a.pc,a.c,of,pc,'linear');g=interp2(a.of,a.pc,a.g,of,pc,'linear');
end

function [ox,fuel,of,c,g,rdot,flux]=rates(pc,model,pt,port,ap,coeff)
b=model.b;ox=coeff*sqrt(max(pt-pc,0));flux=ox/ap;rdot=b.regression_a*flux^b.regression_n;
fuel=b.fuel_density_kg_m3*pi*port*(b.fuel_length_mm/1000)*rdot;
if fuel>0,of=ox/fuel;else,of=0;end
[c,g]=thermo(model,pc,of,false);
end

function e=state(model,t,y,duration,strict)
if nargin<5,strict=true;end
b=model.b;pt=b.tank_initial_MPa+(b.tank_final_MPa-b.tank_initial_MPa)*min(max(t/duration,0),1);
mf=min(max(y(2),0),model.mfuel);
port=sqrt((b.port_initial_mm/1000)^2+4*mf/(pi*b.fuel_density_kg_m3*(b.fuel_length_mm/1000)));
dt=(b.throat_initial_mm+2*b.erosion_radial_mm_s*t)/1000;
assert(dt<b.exit_mm/1000,'侵食によりスロート径が出口径以上になりました');
at=pi*dt^2/4;ap=pi*port^2/4;volume=ap*b.fuel_length_mm/1000+b.dead_volume_cc*1e-6;
lstar=volume/at;eta=b.eta_cstar;
if ~isempty(model.eta)
 a=model.eta;
 if strict,assert(lstar>=a(1,1)-1e-10&&lstar<=a(end,1)+1e-10,'L*が効率CSVの範囲外です。外挿はしません');end
 eta=interp1(a(:,1),a(:,2),min(max(lstar,a(1,1)),a(end,1)),'linear');
end
coeff=b.discharge_coefficient*pi*(b.orifice_mm/1000)^2/4*sqrt(2*b.oxidizer_density_kg_m3*1e6);
lo=0;hi=pt;
for i=1:48
 pc=(lo+hi)/2;[ox,fuel,~,c]=rates(pc,model,pt,port,ap,coeff);
 residual=eta*c*(ox+fuel)/(at*1e6)-pc;
 if residual>0,lo=pc;else,hi=pc;end
end
pc=(lo+hi)/2;[ox,fuel,of,~,~,rdot,flux]=rates(pc,model,pt,port,ap,coeff);
[c,g]=thermo(model,pc,of,strict);residual=eta*c*(ox+fuel)/(at*1e6)-pc;
assert(abs(residual)<=max(1e-8,pc*1e-7),'燃焼室圧力が収束しません');
epsilon=(b.exit_mm/1000/dt)^2;[me,peRatio]=exitState(epsilon,g);pe=pc*peRatio;
momentum=sqrt(2*g^2/(g-1)*(2/(g+1))^((g+1)/(g-1))*(1-peRatio^((g-1)/g)));
divergence=(1+cosd(b.nozzle_half_angle_deg))/2;
cf=divergence*momentum+(pe-b.ambient_MPa)/pc*epsilon;
shockExit=pe*(1+2*g/(g+1)*(me^2-1));supported=pc>b.ambient_MPa&&b.ambient_MPa<=shockExit&&cf>0;
e=struct('time_s',t,'tank_MPa',pt,'chamber_MPa',pc,'exit_MPa',pe,...
 'oxidizer_flow_kg_s',ox,'fuel_flow_kg_s',fuel,'propellant_flow_kg_s',ox+fuel,...
 'oxidizer_used_kg',y(1),'oxidizer_remaining_kg',max(model.mox-y(1),0),...
 'fuel_used_kg',y(2),'fuel_remaining_kg',max(model.mfuel-y(2),0),...
 'port_mm',port*1000,'throat_mm',dt*1000,'regression_mm_s',rdot*1000,...
 'oxidizer_flux_kg_m2_s',flux,'of_ratio',of,'cstar_theory_m_s',c,'cstar_effective_m_s',eta*c,...
 'gamma',g,'eta_cstar',eta,'Lstar_m',lstar,'chamber_volume_cc',volume*1e6,...
 'area_ratio',epsilon,'exit_mach',me,'CF',cf,'thrust_N',cf*pc*1e6*at,...
 'impulse_Ns',y(3),'sliver_percent',100*(1-mf/model.mfuel),...
 'pc_balance_error_MPa',residual,'supersonic_exit_supported',double(supported));
end

function [m,pr]=exitState(epsilon,g)
persistent prevE prevG prevM prevPr
if isequal(prevE,epsilon)&&isequal(prevG,g),m=prevM;pr=prevPr;return;end
area=@(x)(2/(g+1)*(1+(g-1)/2*x^2))^((g+1)/(2*(g-1)))/x;
lo=1;hi=4;
while area(hi)<epsilon,hi=hi*2;assert(hi<=128,'開口比が計算範囲外です');end
for i=1:48
 m=(lo+hi)/2;if area(m)<epsilon,lo=m;else,hi=m;end
end
m=(lo+hi)/2;pr=(1+(g-1)/2*m^2)^(-g/(g-1));
prevE=epsilon;prevG=g;prevM=m;prevPr=pr;
end

function dy=derivative(e)
dy=[e.oxidizer_flow_kg_s;e.fuel_flow_kg_s;e.thrust_N];
end

function y2=advance(model,t,y,h,e,duration)
f=derivative(e);prediction=state(model,t+h,y+h*f,duration,false);
y2=y+h*(f+derivative(prediction))/2;
end

function [rows,stop]=integrate(model,duration,limitOx)
b=model.b;assert(duration/b.time_step_s<=100000,'最大100000区間です');
y=zeros(3,1);t=0;stop='planned_end';e=state(model,t,y,duration);
assert(e.supersonic_exit_supported,'初期状態が超音速出口モデルの範囲外です');rows=e;
for k=1:ceil(duration/b.time_step_s)+2
 if t>=duration-1e-12,break;end
 h=min(b.time_step_s,duration-t);y2=advance(model,t,y,h,e,duration);
 hitOx=limitOx&&y2(1)>=model.mox;hitFuel=y2(2)>=model.mfuel;
 if hitOx||hitFuel
  caps=[model.mox model.mfuel];active=[hitOx hitFuel];times=[inf inf];labels={'oxidizer_depleted','fuel_burnout'};
  for j=1:2
   if ~active(j),continue;end
   a=0;c=h;
   for it=1:32
    mid=(a+c)/2;ym=advance(model,t,y,mid,e,duration);
    if ym(j)>=caps(j),c=mid;else,a=mid;end
   end
   times(j)=(a+c)/2;
  end
  [h,j]=min(times);stop=labels{j};y2=advance(model,t,y,h,e,duration);y2(j)=caps(j);
 end
 next=state(model,t+h,y2,duration);
 if ~next.supersonic_exit_supported,stop='unsupported_nozzle_regime';break;end
 t=t+h;y=y2;e=next;rows(end+1)=e; %#ok<AGROW>
 if hitOx||hitFuel,break;end
end
end

function [value,reason]=demand(model,duration)
[rows,reason]=integrate(model,duration,true);last=rows(end);value=last.oxidizer_used_kg-model.mox;
if strcmp(reason,'oxidizer_depleted')&&last.time_s<duration
 value=(duration-last.time_s)*last.oxidizer_flow_kg_s;
end
end

function s=simulate(b)
model=prepare(b);duration=b.planned_time_s;iterations=0;
if strcmp(b.duration_mode,'match_inventory')
 lo=max(b.time_step_s/10,duration/4);hi=duration*2;
 flo=demand(model,lo);fhi=demand(model,hi);
 for i=1:12,if flo<=0,break;end;lo=lo/2;flo=demand(model,lo);end
 for i=1:12
  if fhi>=0,break;end
  hi=hi*2;[fhi,reason]=demand(model,hi);
  assert(strcmp(reason,'planned_end')||fhi>=0,'酸化剤を消費し切る前に燃え抜け等が発生し、時間整合できません');
 end
 assert(flo<=0&&fhi>=0,'燃焼時間の質量整合を挟む区間が得られません');
 for iterations=1:35
  duration=(lo+hi)/2;f=demand(model,duration);
  if abs(f)<max(1e-10,model.mox*1e-8),break;end
  if f>0,hi=duration;else,lo=duration;end
 end
end
[rows,stop]=integrate(model,duration,true);names=fieldnames(rows);data=struct();
for i=1:numel(names),data.(names{i})=reshape([rows.(names{i})],[],1);end
last=rows(end);actual=last.time_s;assert(actual>0,'有効な燃焼時間がありません');
residual=model.mox-last.oxidizer_used_kg;
matched=strcmp(b.duration_mode,'match_inventory')&&abs(residual)<model.mox*2e-7&&abs(actual-duration)<max(1e-6,duration*1e-6);
messages={};
if isempty(b.cea_csv),messages{end+1}='c*・gammaは入力した固定値です。CEA計算・実データ補間は未使用です。';end
if isempty(b.eta_curve_csv),messages{end+1}='効率は一定の仮定値です。L*から効率を予測した結果ではありません。';end
if actual<duration-1e-6,messages{end+1}='圧力履歴の終端より前に停止しています。最終行Ptは入力最終Ptと異なる場合があります。';end
if min(data.exit_MPa)<b.ambient_MPa,messages{end+1}='過膨張区間があります。剥離・内部衝撃波の詳細は計算していません。';end
if strcmp(b.duration_mode,'match_inventory')&&~matched,messages{end+1}='燃焼時間と充填量の整合が未完了です。停止理由を確認してください。';end
if isempty(b.eta_curve_csv),etaSource='constant_assumption';else,etaSource='supplied_Lstar_eta_curve';end
if isempty(b.cea_csv),thermoSource='constant_assumption';else,thermoSource='supplied_CEA_grid';end
summary=struct('stop_reason',stop,'planned_time_s',b.planned_time_s,'pressure_history_duration_s',duration,...
 'actual_burn_time_s',actual,'duration_fit_iterations',iterations,'duration_fit_matched',matched,...
 'oxidizer_loaded_kg',model.mox,'oxidizer_used_kg',last.oxidizer_used_kg,'oxidizer_remaining_kg',max(residual,0),...
 'fuel_initial_kg',model.mfuel,'fuel_used_kg',last.fuel_used_kg,'total_impulse_Ns',last.impulse_Ns,...
 'average_thrust_N',last.impulse_Ns/actual,'final_tank_MPa',last.tank_MPa,...
 'final_port_mm',last.port_mm,'final_sliver_percent',last.sliver_percent,...
 'min_Lstar_m',min(data.Lstar_m),'max_Lstar_m',max(data.Lstar_m),...
 'min_eta',min(data.eta_cstar),'max_eta',max(data.eta_cstar),...
 'impulse_target_met',last.impulse_Ns>=b.target_impulse_Ns,'average_target_met',last.impulse_Ns/actual>=b.target_average_N,...
 'pc_min_met',min(data.chamber_MPa)>=b.pc_min_MPa,'Lstar_min_met',min(data.Lstar_m)>=b.lstar_min_m,...
 'sliver_min_met',last.sliver_percent>=b.sliver_min_percent,...
 'max_pc_balance_error_MPa',max(abs(data.pc_balance_error_MPa)),...
 'efficiency_source',etaSource,'thermo_source',thermoSource,...
 'endpoint_convention','Last row is the firing-side limit; shutdown transients are not modeled.',...
 'messages',{messages});
s=struct('inputs',b,'summary',summary,'data',data,'eta_curve',model.eta);
end

function txt=report(s)
v=s.summary;
txt=sprintf(['停止理由: %s\n予定 / 終了時間: %.6f / %.6f s\n圧力履歴設定時間: %.6f s\n'...
 '酸化剤消費 / 残量: %.6f / %.6f kg\n燃料消費: %.6f kg\n力積 / 平均推力: %.3f N s / %.3f N\n'...
 '終了時タンク圧: %.6f MPa\n最終ポート径 / 残存率: %.4f mm / %.3f %%\n'...
 'L*範囲: %.5f - %.5f m\neta範囲: %.5f - %.5f\n効率出典: %s\n'...
 '圧力つり合い最大誤差: %.3g MPa\n\nモデル上の要求比較（1=満たす、0=満たさない）\n'...
 '力積: %d / 平均推力: %d / 最低Pc: %d / 最低L*: %d / 最小残存率: %d\n'],...
 v.stop_reason,v.planned_time_s,v.actual_burn_time_s,v.pressure_history_duration_s,...
 v.oxidizer_used_kg,v.oxidizer_remaining_kg,v.fuel_used_kg,v.total_impulse_Ns,v.average_thrust_N,...
 v.final_tank_MPa,v.final_port_mm,v.final_sliver_percent,v.min_Lstar_m,v.max_Lstar_m,...
 v.min_eta,v.max_eta,v.efficiency_source,v.max_pc_balance_error_MPa,...
 v.impulse_target_met,v.average_target_met,v.pc_min_met,v.Lstar_min_met,v.sliver_min_met);
for i=1:numel(v.messages),txt=sprintf('%s\n%s',txt,v.messages{i});end
end

function b=loadCase(path)
v=jsondecode(fileread(path));if isfield(v,'burn_inputs'),b=v.burn_inputs;else,b=v;end
keys={'cea_csv','eta_curve_csv'};
for i=1:2
 value=b.(keys{i});
 if ~isempty(value)&&isempty(regexp(value,'^([A-Za-z]:[\\/]|/|\\\\)','once'))
  b.(keys{i})=fullfile(fileparts(path),value);
 end
end
end

function exportData(folder,s)
if ~isfolder(folder),mkdir(folder);end
b=s.inputs;keys={'cea_csv','eta_curve_csv'};names={'used_cea.csv','used_eta_curve.csv'};
for i=1:2
 if ~isempty(b.(keys{i}))
  target=fullfile(folder,names{i});if ~strcmp(b.(keys{i}),target),copyfile(b.(keys{i}),target);end
  b.(keys{i})=names{i};
 end
end
writeJSON(fullfile(folder,'burn_case.json'),struct('burn_inputs',b));
writeJSON(fullfile(folder,'burn_summary.json'),s.summary);
fid=fopen(fullfile(folder,'burn_summary.txt'),'w','n','UTF-8');assert(fid>=0,'Cannot open file');
cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',report(s));clear cleanup;
d=s.data;keys=fieldnames(d);t=table();
for i=1:numel(keys),t.(keys{i})=d.(keys{i})(:);end
writetable(t,fullfile(folder,'burn_history.csv'));
keys={'time_s','Lstar_m','eta_cstar','cstar_theory_m_s','cstar_effective_m_s','chamber_volume_cc','port_mm','throat_mm'};
etaTable=t(:,keys);
etaTable.eta_source=repmat(string(s.summary.efficiency_source),height(t),1);
etaTable.thermo_source=repmat(string(s.summary.thermo_source),height(t),1);
writetable(etaTable,fullfile(folder,'Lstar_eta_history.csv'));
end

function writeJSON(path,data)
fid=fopen(path,'w','n','UTF-8');assert(fid>=0,'Cannot open file');cleanup=onCleanup(@()fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s',jsonencode(data,'PrettyPrint',true));
end

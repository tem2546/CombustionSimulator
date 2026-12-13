function varargout = subaru_core(action,varargin)
% SUBARU_CORE Initial-state feasibility model. Base MATLAB only (R2024a+).
% [r,p] = subaru_core('defaults');
% s = subaru_core('solve',r,p);
% e = subaru_core('evaluate',r,p,Pc_MPa[,oxidizer_flow_kg_s]);
% txt = subaru_core('report',s);
% subaru_core('export',folder,r,p,s);
% Public units: N, s, MPa absolute, kg/s, mm. No transient burn model or CEA run.
switch lower(action)
    case 'defaults'
        [r,p]=defaults(); varargout={r,p};
    case 'solve'
        varargout={solveCase(varargin{1},varargin{2})};
    case 'evaluate'
        varargout={evaluate(varargin{:})};
    case 'report'
        varargout={report(varargin{1})};
    case 'export'
        exportData(varargin{:});
    otherwise
        error('SUBARU:Action','Unknown action: %s',action);
end
end

function [r,p]=defaults()
r=struct('total_impulse_Ns',745,'average_thrust_N',245,'burn_time_s',3,...
    'required_thrust_N',300,'pc_min_MPa',1.5,...
    'oxidizer_flow_kg_s',0.14082249495125135,'throat_min_mm',12.5);
p=struct('of_ratio',3.5,'cstar_m_s',1640,'eta_cstar',0.8,'gamma',1.151,...
    'ambient_MPa',0.1013,'tank_MPa',4.1,'flow_reference_pc_MPa',2,...
    'structural_pc_max_MPa',5,'pc_tank_ratio_max',0.5,...
    'flow_model','pressure','selection','auto','manual_pc_MPa',2);
end

function validateInputs(r,p)
objects={r,p};
for j=1:2
    names=fieldnames(objects{j});
    for i=1:numel(names)
        value=objects{j}.(names{i});
        if ischar(value) || isstring(value), continue; end
        if ~isnumeric(value) || ~isscalar(value) || ~isfinite(value) || value<=0
            error('SUBARU:Input','%s: 正の有限数値を入力してください',names{i});
        end
    end
end
assert(p.gamma>1 && p.gamma<=2,'比熱比は 1 < gamma <= 2 が必要です');
assert(p.eta_cstar<=1,'c* 効率は 0 < eta <= 1 が必要です');
assert(p.pc_tank_ratio_max<1,'Pc/Pt上限は 0 < ratio < 1 が必要です');
assert(any(strcmp(p.flow_model,{'pressure','constant'})),'不明な供給モデル');
assert(any(strcmp(p.selection,{'auto','manual'})),'不明な選択モード');
if strcmp(p.flow_model,'pressure')
    assert(p.flow_reference_pc_MPa<p.tank_MPa,'流量基準Pcはタンク圧未満が必要です');
end
end

function [lo,hi,chokePc]=pressureLimits(r,p)
critical=(2/(p.gamma+1))^(p.gamma/(p.gamma-1));
chokePc=p.ambient_MPa/critical;
lo=max(r.pc_min_MPa,chokePc*(1+1e-8));
hi=min(p.structural_pc_max_MPa,p.pc_tank_ratio_max*p.tank_MPa);
assert(hi>lo,'圧力探索範囲がありません。最低Pc・上限・周囲圧を確認してください');
end

function e=evaluate(r,p,pc,q)
assert(all(isfinite(pc(:))) && all(pc(:)>p.ambient_MPa) && all(pc(:)<p.tank_MPa),...
    '評価範囲は周囲圧 < Pc < タンク圧が必要です');
g=p.gamma;
cf=sqrt(2*g^2/(g-1)*(2/(g+1))^((g+1)/(g-1)).*...
    (1-(p.ambient_MPa./pc).^((g-1)/g)));
available=ones(size(pc))*r.oxidizer_flow_kg_s;
if strcmp(p.flow_model,'pressure')
    available=available.*sqrt((p.tank_MPa-pc)/(p.tank_MPa-p.flow_reference_pc_MPa));
end
if nargin<4, q=available; end
assert(all(isfinite(q(:))) && all(q(:)>=0),'酸化剤流量は有限の非負値が必要です');
ceff=p.eta_cstar*p.cstar_m_s;
factor=1+1/p.of_ratio;
prop=q*factor;
requiredProp=r.required_thrust_N./(cf*ceff);
requiredOx=requiredProp/factor;
diameter=1000*sqrt(4*ceff*prop./(pi*pc*1e6));
diameterFlow=pc*1e6*(pi*(r.throat_min_mm/1000)^2/4)/(ceff*factor);
thrust=cf.*ceff.*prop;
e=struct('pc_MPa',pc,'cf',cf,'available_ox_kg_s',available,...
    'oxidizer_kg_s',q,'fuel_kg_s',q/p.of_ratio,'propellant_kg_s',prop,...
    'required_propellant_kg_s',requiredProp,'required_ox_kg_s',requiredOx,...
    'diameter_flow_kg_s',diameterFlow,'throat_mm',diameter,'thrust_N',thrust,...
    'flow_margin_kg_s',q-requiredOx,'diameter_margin_mm',diameter-r.throat_min_mm,...
    'thrust_margin_N',thrust-r.required_thrust_N);
end

function m=constraintVector(r,p,pc)
e=evaluate(r,p,pc);
m=[e.flow_margin_kg_s(:)/r.oxidizer_flow_kg_s,...
    e.diameter_margin_mm(:)/r.throat_min_mm];
end

function value=oneMargin(r,p,x,col)
m=constraintVector(r,p,x); value=m(col);
end

function x=bisect(fun,a,b)
fa=fun(a);
for i=1:55
    m=(a+b)/2; fm=fun(m);
    if (fa>=0)==(fm>=0), a=m; fa=fm; else, b=m; end
end
x=(a+b)/2;
end

function s=solveCase(r,p)
validateInputs(r,p);
[lo,hi,chokePc]=pressureLimits(r,p);
scan=linspace(lo,hi,4001); critical=[];
if strcmp(p.flow_model,'pressure')
    a=(p.gamma-1)/p.gamma;
    derivative=@(pc)-1+(p.ambient_MPa./pc).^a.*(1+a*(p.tank_MPa-pc)./pc);
    if derivative(lo)*derivative(hi)<0
        critical=bisect(derivative,lo,hi); scan=unique([scan critical]);
    end
end
margins=constraintVector(r,p,scan); roots=[lo hi critical];
for col=1:2
    changes=find(margins(1:end-1,col).*margins(2:end,col)<0);
    for k=changes'
        roots(end+1)=bisect(@(x)oneMargin(r,p,x,col),scan(k),scan(k+1)); %#ok<AGROW>
    end
    roots=[roots scan(margins(:,col)==0)]; %#ok<AGROW>
end
cuts=unique(roots); intervals=zeros(0,2);
for i=1:numel(cuts)-1
    if all(constraintVector(r,p,(cuts(i)+cuts(i+1))/2)>=-1e-10)
        intervals(end+1,:)=[cuts(i) cuts(i+1)]; %#ok<AGROW>
    end
end
isolated=[];
for x=cuts
    if all(constraintVector(r,p,x)>=-1e-10), isolated(end+1)=x; end %#ok<AGROW>
end
automatic=max([intervals(:,2)' isolated]);
if strcmp(p.selection,'manual')
    selected=p.manual_pc_MPa;
    assert(selected>=lo && selected<=hi,'手動Pcは %.6g - %.6g MPa の範囲内で入力してください',lo,hi);
elseif ~isempty(automatic)
    selected=automatic;
else
    [~,index]=max(min(margins,[],2)); selected=scan(index);
end
e=evaluate(r,p,selected); normalized=constraintVector(r,p,selected);
feasible=all(normalized>=-1e-9);
boundary=feasible && any(normalized<1e-5);
if boundary, status='BOUNDARY'; elseif feasible, status='PASS'; else, status='FAIL'; end
fromAverage=r.average_thrust_N*r.burn_time_s;
delta=r.total_impulse_Ns-fromAverage;
warnings={};
if abs(delta)>max(1e-9,1e-6*r.total_impulse_Ns)
    warnings{end+1}=sprintf('I != Favg*tb: difference %+.6g N s (%+.3f%%).',delta,100*delta/r.total_impulse_Ns);
end
if r.required_thrust_N<max(r.average_thrust_N,r.total_impulse_Ns/r.burn_time_s)
    warnings{end+1}='Initial required thrust is below an average-thrust target; review the intended thrust history.';
end
if chokePc>r.pc_min_MPa
    warnings{end+1}='Some requested pressures are outside the choked optimal-expansion assumption and were excluded.';
end
if isempty(automatic)
    warnings{end+1}='No feasible initial state; the displayed point is diagnostic only.';
end
if boundary
    warnings{end+1}='At least one initial-state constraint has zero numerical margin; no design allowance is included.';
end
performance=struct('impulse_from_average_Ns',fromAverage,'impulse_residual_Ns',delta,...
    'mean_from_impulse_N',r.total_impulse_Ns/r.burn_time_s,...
    'constant_initial_thrust_impulse_Ns',e.thrust_N*r.burn_time_s,...
    'mean_impulse_achievement','UNDETERMINED: no transient burn model');
s=struct('requirements',r,'profile',p,'point',e,'status',status,...
    'feasible_initial_state',feasible,'boundary',boundary,...
    'feasible_intervals_MPa',intervals,'automatic_pc_MPa',automatic,...
    'pressure_interval_MPa',[lo hi],'performance',performance,...
    'warnings',{warnings},'assumptions',{{...
    'Initial-state algebraic model; no burn-time integration.',...
    'Constant O/F, c*, gamma and c* efficiency; CEA is not run.',...
    'Optimal expansion Pe=Pa at each pressure; not a fixed exit geometry.',...
    'Flow is a model/calibration value, not a measured result.',...
    'Pressure-flow scaling uses a single-phase sqrt(delta-P) approximation.',...
    'Pc/Ptank upper ratio is an editable example constraint, not a stability criterion.'}});
end

function txt=report(s)
x=s.point; r=s.requirements; v=s.performance;
switch s.status
    case 'PASS', title='初期条件を満たす';
    case 'BOUNDARY', title='初期条件の境界（余裕なし）';
    otherwise, title='初期条件を満たさない';
end
txt=sprintf(['%s\n\n選択燃焼室圧力  %.6f MPa\n'...
    '酸化剤流量（モデル） %.6f kg/s\n必要最低酸化剤流量  %.6f kg/s\n'...
    '流量余裕  %+.6f kg/s\n計算スロート径  %.4f mm\n最小スロート径  %.4f mm\n'...
    '径余裕  %+.4f mm\n初期推力  %.3f N / 必要 %.3f N\n'...
    '推進剤 / 燃料流量  %.6f / %.6f kg/s\nCF  %.6f\n\n'...
    '指定I = %.3f N s\n平均推力 x 時間 = %.3f N s\n整合性残差 = %+.3f N s\n'...
    'I / tb = %.3f N\n初期推力一定と仮定した参考力積 = %.3f N s\n'...
    '平均推力・力積の達成：未判定（時間積分なし）\n\n'...
    '成立圧力区間 [MPa]: %s\n\n'...
    'O/F・c*・gamma・効率は固定。各Pcで最適膨張を仮定。実測値ではありません。\n'],...
    title,x.pc_MPa,x.oxidizer_kg_s,x.required_ox_kg_s,x.flow_margin_kg_s,...
    x.throat_mm,r.throat_min_mm,x.diameter_margin_mm,x.thrust_N,r.required_thrust_N,...
    x.propellant_kg_s,x.fuel_kg_s,x.cf,r.total_impulse_Ns,v.impulse_from_average_Ns,...
    v.impulse_residual_Ns,v.mean_from_impulse_N,v.constant_initial_thrust_impulse_Ns,...
    mat2str(s.feasible_intervals_MPa,7));
for i=1:numel(s.warnings), txt=sprintf('%s\n%s',txt,s.warnings{i}); end
end

function exportData(folder,r,p,s)
if ~isfolder(folder), mkdir(folder); end
writeJSON(fullfile(folder,'case.json'),struct('requirements',r,'profile',p));
writeJSON(fullfile(folder,'result.json'),s);
fid=fopen(fullfile(folder,'summary.txt'),'w','n','UTF-8');
assert(fid>=0,'Cannot open summary file');
cleanup=onCleanup(@()fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s',report(s));
pc=linspace(s.pressure_interval_MPa(1),s.pressure_interval_MPa(2),601)';
e=evaluate(r,p,pc);
e.feasible_initial=double(e.flow_margin_kg_s>=-1e-12 & e.diameter_margin_mm>=-1e-9);
names=fieldnames(e); t=table();
for i=1:numel(names), t.(names{i})=e.(names{i})(:); end
writetable(t,fullfile(folder,'pressure_sweep.csv'));
end

function writeJSON(path,data)
fid=fopen(path,'w','n','UTF-8');
assert(fid>=0,'Cannot open JSON file');
cleanup=onCleanup(@()fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s',jsonencode(data,'PrettyPrint',true));
end

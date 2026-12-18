function fig=subaru_transient_gui()
% SUBARU_TRANSIENT_GUI Time-history, consumption, L* and efficiency interface.
b=subaru_transient_core('defaults');result=[];dirty=true;suppress=false;
fig=uifigure('Name','SUBARU | 時刻歴・消費量・L*と効率','Position',[40 40 1500 940],'Visible','off');
outer=uigridlayout(fig,[3 1]);outer.RowHeight={65,'1x',30};
header=uilabel(outer,'Text',{'燃焼時刻歴・消費量・L*とc*効率',...
 '単ポート・準定常 | タンク圧は指定線形履歴 | 効率は入力値または実験CSV'},'FontSize',17,'FontWeight','bold');header.Layout.Row=1;
body=uigridlayout(outer,[1 2]);body.Layout.Row=2;body.ColumnWidth={370,'1x'};
side=uigridlayout(body,[7 1]);side.RowHeight={'1x',34,34,40,34,34,36};
forms=uitabgroup(side);forms.Layout.Row=1;
groups={{'tank_initial_MPa','tank_final_MPa','planned_time_s','time_step_s','oxidizer_load_cc','oxidizer_density_kg_m3','orifice_mm','discharge_coefficient'},...
 {'fuel_density_kg_m3','fuel_length_mm','port_initial_mm','fuel_outer_mm','regression_a','regression_n','dead_volume_cc'},...
 {'throat_initial_mm','exit_mm','nozzle_half_angle_deg','erosion_radial_mm_s','ambient_MPa','cstar_theory_m_s','gamma','eta_cstar'},...
 {'lstar_min_m','target_impulse_Ns','target_average_N','pc_min_MPa','sliver_min_percent'}};
labels={{'初期タンク圧 [MPa abs]','最終タンク圧 [MPa abs]','燃焼予定時間 [s]','時間刻み [s]',...
 '酸化剤充填液量 [cc]','酸化剤密度 [kg/m3]','オリフィス径 [mm]','流量係数 Cd [-]'},...
 {'燃料密度 [kg/m3]','燃料軸長 [mm]','初期ポート径 [mm]','燃料外径 [mm]','後退則 a [SI]','後退則 n [-]','追加燃焼室容積 [cc]'},...
 {'初期スロート径 [mm]','出口径 [mm]','円錐半頂角 [deg]','半径侵食速度 [mm/s]','周囲圧 [MPa abs]',...
 '理論c* 固定値 [m/s]','gamma 固定値 [-]','c*効率 固定値 [-]'},...
 {'最小L* [m]','要求力積 [N s]','要求平均推力 [N]','最低燃焼室圧 [MPa abs]','最小燃料残存率 [%]'}};
titles={'タンク・時間','燃料','ノズル・物性','要求'};controls=struct();
for j=1:4
 tab=uitab(forms,'Title',titles{j});items=groups{j};
 gl=uigridlayout(tab,[numel(items)+1 2],'Scrollable','on');gl.ColumnWidth={'1x',115};
 gl.RowHeight=[repmat({48},1,numel(items)),{100}];
 for i=1:numel(items)
  label=uilabel(gl,'Text',labels{j}{i},'WordWrap','on');label.Layout.Row=i;label.Layout.Column=1;
  ef=uieditfield(gl,'numeric','Value',b.(items{i}),'ValueDisplayFormat','%.10g','ValueChangedFcn',@changed);
  ef.Layout.Row=i;ef.Layout.Column=2;controls.(items{i})=ef;
 end
 hint=uitextarea(gl,'Value',{'単ポート・外形固定。','aは rdot[m/s]=a G^n のSI単位系。','充填液量とタンク全容積は別です。'},'Editable','off');
 hint.Layout.Row=numel(items)+1;hint.Layout.Column=[1 2];
end
mode=uidropdown(side,'Items',{'予定時間を固定','充填量と最終圧から時間を整合'},...
 'ItemsData',{'scheduled','match_inventory'},'Value','scheduled','ValueChangedFcn',@changed);mode.Layout.Row=2;
row=uigridlayout(side,[1 2]);row.Layout.Row=3;row.Padding=[0 0 0 0];
uibutton(row,'Text','CEA CSVを選択','ButtonPushedFcn',@(~,~)chooseCSV('cea'));
uibutton(row,'Text','L*–効率CSVを選択','ButtonPushedFcn',@(~,~)chooseCSV('eta'));
source=uilabel(side,'Text','物性：固定入力 / 効率：一定仮定','WordWrap','on');source.Layout.Row=4;
btn=uibutton(side,'Text','計算・表とグラフを更新','ButtonPushedFcn',@calculate);btn.Layout.Row=5;
row=uigridlayout(side,[1 3]);row.Layout.Row=6;row.Padding=[0 0 0 0];
uibutton(row,'Text','条件を開く','ButtonPushedFcn',@openCase);uibutton(row,'Text','条件を保存','ButtonPushedFcn',@saveCase);
uibutton(row,'Text','例示設定','ButtonPushedFcn',@reset);
exportButton=uibutton(side,'Text','全時刻CSV・L*表・PNG・JSONを出力','ButtonPushedFcn',@exportResults);exportButton.Layout.Row=7;
main=uigridlayout(body,[2 1]);main.RowHeight={45,'1x'};
status=uilabel(main,'Text','計算準備中','FontSize',12,'FontWeight','bold','WordWrap','on');status.Layout.Row=1;
tabs=uitabgroup(main);tabs.Layout.Row=2;
tab=uitab(tabs,'Title','数値・要求比較');gl=uigridlayout(tab,[1 1]);summary=uitextarea(gl,'Editable','off','FontSize',13);
plotNames={'burn_history','Lstar_eta','Lstar_eta_3d'};plotLabels={'時刻歴グラフ','L*・効率グラフ','L*–効率–時刻 3D'};plotTabs=gobjects(1,3);
for i=1:3,plotTabs(i)=uitab(tabs,'Title',plotLabels{i});end
tab=uitab(tabs,'Title','全パラメータ時刻表');gl=uigridlayout(tab,[1 1]);tableAll=uitable(gl);
tab=uitab(tabs,'Title','L*・効率時刻表');gl=uigridlayout(tab,[1 1]);tableEta=uitable(gl);
footer=uilabel(outer,'Text','表は最大2000行を表示。CSVには全行を保存。最終行は停止直前の燃焼側の値です。');footer.Layout.Row=3;
calculate();fig.Visible='on';

 function changed(~,~)
  if suppress,return;end
  dirty=true;exportButton.Enable='off';status.Text='入力変更あり：再計算が必要です（表示は前回結果）';
  if isempty(b.cea_csv),left='物性：固定入力';else,left='物性：CEA表';end
  if isempty(b.eta_curve_csv),right='効率：一定仮定';else,right='効率：L*実験曲線';end
  source.Text=[left ' / ' right];
 end
 function bb=readForm()
  bb=b;names=fieldnames(controls);for k=1:numel(names),bb.(names{k})=controls.(names{k}).Value;end
  bb.duration_mode=mode.Value;
 end
 function setForm(bb)
  suppress=true;b=bb;names=fieldnames(controls);for k=1:numel(names),controls.(names{k}).Value=bb.(names{k});end
  mode.Value=bb.duration_mode;suppress=false;changed();
 end
 function calculate(~,~)
  try
   status.Text='計算中…';drawnow;bb=readForm();ss=subaru_transient_core('run',bb);
   for k=1:3
    aa=subaru_transient_plot(plotNames{k},plotTabs(k),ss);
    if k==3,axtoolbar(aa,{'rotate','zoomin','zoomout','restoreview'});end
   end
   summary.Value=splitlines(string(subaru_transient_core('report',ss)));
   d=ss.data;names=fieldnames(d);t=table();for k=1:numel(names),t.(names{k})=d.(names{k})(:);end
   idx=unique(round(linspace(1,height(t),min(2000,height(t)))));
   tableAll.Data=t(idx,:);tableAll.ColumnName=names;
   etaKeys={'time_s','Lstar_m','eta_cstar','cstar_theory_m_s','cstar_effective_m_s','port_mm','throat_mm'};
   tableEta.Data=t(idx,etaKeys);tableEta.ColumnName=etaKeys;
   b=bb;result=ss;dirty=false;exportButton.Enable='on';
   status.Text=sprintf('終了 %.4f s | 酸化剤 %.5f kg | 力積 %.2f N s | %d行',ss.summary.actual_burn_time_s,ss.summary.oxidizer_used_kg,ss.summary.total_impulse_Ns,height(t));
  catch ex
   dirty=true;result=[];exportButton.Enable='off';status.Text='計算エラー：表示中の旧結果は無効です';uialert(fig,ex.message,'入力・計算エラー');
  end
 end
 function chooseCSV(kind)
  [name,folder]=uigetfile('*.csv','CSVを選択');if isequal(name,0),return;end
  if strcmp(kind,'cea'),b.cea_csv=fullfile(folder,name);else,b.eta_curve_csv=fullfile(folder,name);end
  changed();
 end
 function openCase(~,~)
  [name,folder]=uigetfile('*.json','燃焼条件JSONを選択');if isequal(name,0),return;end
  try,bb=subaru_transient_core('loadcase',fullfile(folder,name));setForm(bb);calculate();
  catch ex,uialert(fig,ex.message,'読込エラー');end
 end
 function saveCase(~,~)
  [name,folder]=uiputfile('*.json','条件を保存','burn_case.json');if isequal(name,0),return;end
  try
   bb=readForm();keys={'cea_csv','eta_curve_csv'};
   for k=1:2
    if ~isempty(bb.(keys{k}))
     [~,stem]=fileparts(name);targetName=[stem '_' strrep(keys{k},'_csv','.csv')];target=fullfile(folder,targetName);
     if ~strcmp(bb.(keys{k}),target),copyfile(bb.(keys{k}),target);end;bb.(keys{k})=targetName;
    end
   end
   fid=fopen(fullfile(folder,name),'w','n','UTF-8');assert(fid>=0,'Cannot open file');cleanup=onCleanup(@()fclose(fid)); %#ok<NASGU>
   fprintf(fid,'%s',jsonencode(struct('burn_inputs',bb),'PrettyPrint',true));
  catch ex,uialert(fig,ex.message,'保存エラー');end
 end
 function reset(~,~),setForm(subaru_transient_core('defaults'));calculate();end
 function exportResults(~,~)
  if dirty||isempty(result),return;end
  folder=uigetdir(pwd,'結果の出力先');if isequal(folder,0),return;end
  target=fullfile(folder,['subaru_burn_' char(datetime('now','Format','yyyyMMdd_HHmmss_SSS'))]);
  try
   subaru_transient_core('export',target,result);subaru_transient_export_plots(target,result);
   uialert(fig,['出力先: ' target],'出力完了','Icon','success');
  catch ex,uialert(fig,ex.message,'出力エラー');end
 end
end

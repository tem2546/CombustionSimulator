function fig = subaru_simulator()
% SUBARU_SIMULATOR Japanese GUI. Run subaru_simulator in this folder.
% Base MATLAB R2024a+; no toolboxes or Python integration required.
[r,p]=subaru_core('defaults');
result=[]; dirty=true; suppress=false;
fig=uifigure('Name','SUBARU | 酸化剤流量・スロート径 比較シミュレーター',...
    'Position',[50 50 1460 920],'Visible','off');
outer=uigridlayout(fig,[3 1]); outer.RowHeight={64,'1x',30};
header=uilabel(outer,'Text',{'酸化剤流量とスロート径の成立条件',...
    'SUBARU初期状態モデル | 資料例の固定物性プロファイル | CEA未実行・実測値ではありません'},...
    'FontSize',17,'FontWeight','bold','FontColor',[.10 .20 .30]);
header.Layout.Row=1;
body=uigridlayout(outer,[1 2]); body.Layout.Row=2; body.ColumnWidth={365,'1x'};
side=uigridlayout(body,[6 1]); side.RowHeight={'1x',36,36,36,36,36};
forms=uitabgroup(side); forms.Layout.Row=1;
basic=uitab(forms,'Title','7つの入力'); advanced=uitab(forms,'Title','モデル設定・仮定');
reqKeys={'total_impulse_Ns','average_thrust_N','burn_time_s','required_thrust_N',...
    'pc_min_MPa','oxidizer_flow_kg_s','throat_min_mm'};
reqLabels={'トータルインパルス [N s]','平均推力 [N]','燃焼時間 [s]',...
    '必要初期推力 [N]','最低燃焼室圧力 [MPa・絶対圧]',...
    '供給可能酸化剤流量 [kg/s]','最小スロート径 [mm]'};
proKeys={'of_ratio','cstar_m_s','eta_cstar','gamma','ambient_MPa','tank_MPa',...
    'flow_reference_pc_MPa','structural_pc_max_MPa','pc_tank_ratio_max','manual_pc_MPa'};
proLabels={'O/F [-]','理論c* [m/s]','c*効率 [-]','比熱比 gamma [-]',...
    '周囲圧 [MPa・絶対圧]','初期タンク圧 [MPa・絶対圧]','流量基準Pc [MPa]',...
    '構造Pc上限 [MPa]','Pc/タンク圧 上限 [-]','手動評価Pc [MPa]'};
controls=struct();
bg=uigridlayout(basic,[16 1],'Scrollable','on');
bg.RowHeight=[repmat({26,31},1,7),{8,170}];
for i=1:numel(reqKeys)
    lab=uilabel(bg,'Text',reqLabels{i}); lab.Layout.Row=2*i-1;
    ef=uieditfield(bg,'numeric','Value',r.(reqKeys{i}),'ValueDisplayFormat','%.10g',...
        'ValueChangedFcn',@markDirty); ef.Layout.Row=2*i; controls.(reqKeys{i})=ef;
end
hint=uitextarea(bg,'Value',{'差圧補正モードでは、入力流量は',...
    '「基準Pc」での供給流量です。',...
    '基準Pc・タンク圧は設定タブ。','',...
    '流量は必要流量と、径は最小径と比較。',...
    '異なる単位同士は直接比較しません。'},'Editable','off'); hint.Layout.Row=16;
pg=uigridlayout(advanced,[15 2],'Scrollable','on'); pg.ColumnWidth={'1x',110};
pg.RowHeight=[repmat({33},1,10),{26,34,26,34,130}];
for i=1:numel(proKeys)
    lab=uilabel(pg,'Text',proLabels{i}); lab.Layout.Row=i; lab.Layout.Column=1;
    ef=uieditfield(pg,'numeric','Value',p.(proKeys{i}),'ValueDisplayFormat','%.10g',...
        'ValueChangedFcn',@markDirty); ef.Layout.Row=i; ef.Layout.Column=2;
    controls.(proKeys{i})=ef;
end
lab=uilabel(pg,'Text','供給モデル'); lab.Layout.Row=11; lab.Layout.Column=1;
flow=uidropdown(pg,'Items',{'差圧補正：基準Pcでの流量','一定流量：入力値を各Pcで維持'},...
    'ItemsData',{'pressure','constant'},'Value',p.flow_model,'ValueChangedFcn',@markDirty);
flow.Layout.Row=12; flow.Layout.Column=[1 2];
lab=uilabel(pg,'Text','圧力の選択'); lab.Layout.Row=13; lab.Layout.Column=1;
selection=uidropdown(pg,'Items',{'自動：成立する最大Pc','手動：指定Pcを評価'},...
    'ItemsData',{'auto','manual'},'Value',p.selection,'ValueChangedFcn',@markDirty);
selection.Layout.Row=14; selection.Layout.Column=[1 2];
hint=uitextarea(pg,'Value',{'最適膨張 Pe=Pa。O/F・c*・gamma・効率は固定。',...
    'Pc/Pt上限は資料例の任意制約です。',...
    '燃焼振動や構造安全性の判定式ではありません。'},'Editable','off');
hint.Layout.Row=15; hint.Layout.Column=[1 2];
calculateButton=uibutton(side,'Text','計算・グラフ更新','ButtonPushedFcn',@calculate); calculateButton.Layout.Row=2;
row=uigridlayout(side,[1 3]); row.Layout.Row=3; row.Padding=[0 0 0 0];
uibutton(row,'Text','資料例 2.0','ButtonPushedFcn',@(~,~)preset(2));
uibutton(row,'Text','資料例 1.8','ButtonPushedFcn',@(~,~)preset(1.8));
uibutton(row,'Text','初期設定','ButtonPushedFcn',@(~,~)preset([]));
row=uigridlayout(side,[1 2]); row.Layout.Row=4; row.Padding=[0 0 0 0];
uibutton(row,'Text','条件JSONを開く','ButtonPushedFcn',@openCase);
uibutton(row,'Text','条件JSONを保存','ButtonPushedFcn',@saveCase);
exportButton=uibutton(side,'Text','CSV・JSON・比較図PNGを出力','ButtonPushedFcn',@exportResults); exportButton.Layout.Row=5;
burnButton=uibutton(side,'Text','時間履歴・酸化剤消費・L*解析を開く','ButtonPushedFcn',@(~,~)subaru_transient_gui());burnButton.Layout.Row=6;
main=uigridlayout(body,[3 1]); main.ColumnWidth={'1x'}; main.RowHeight={42,45,'1x'};
status=uilabel(main,'Text','計算準備中','FontSize',13,'FontWeight','bold','WordWrap','on'); status.Layout.Row=1;
sliderRow=uigridlayout(main,[1 3]); sliderRow.Layout.Row=2; sliderRow.ColumnWidth={105,'1x',80};
uilabel(sliderRow,'Text','手動Pc [MPa]');
slider=uislider(sliderRow,'Limits',[1.5 2.05],'Value',2,'ValueChangedFcn',@sliderChanged);
pcLabel=uilabel(sliderRow,'Text','2.0000');
tabs=uitabgroup(main); tabs.Layout.Row=3;
summaryTab=uitab(tabs,'Title','数値・判定');
sg=uigridlayout(summaryTab,[1 1]);
summary=uitextarea(sg,'Editable','off','FontSize',13);
plotNames={'comparison_2d','design_space_3d','throat_comparison_3d'};
plotLabels={'2D 比較グラフ','3D 成立領域','3D 径比較'};
plotTabs=gobjects(1,3);
for i=1:3, plotTabs(i)=uitab(tabs,'Title',plotLabels{i}); end
footer=uilabel(outer,'Text','3D図は軸ツールバーから回転・拡大できます。緑色＝初期条件の成立領域。平均推力・力積の達成は未判定。'); footer.Layout.Row=3;
calculate(); fig.Visible='on';

    function markDirty(~,~)
        if suppress, return; end
        dirty=true; exportButton.Enable='off';
        status.Text='入力変更あり：計算・グラフ更新が必要です（表示は前回結果）';
    end

    function [rr,pp]=readForm()
        [rr,pp]=subaru_core('defaults');
        for j=1:numel(reqKeys), rr.(reqKeys{j})=controls.(reqKeys{j}).Value; end
        for j=1:numel(proKeys), pp.(proKeys{j})=controls.(proKeys{j}).Value; end
        pp.flow_model=flow.Value; pp.selection=selection.Value;
    end

    function setForm(rr,pp)
        suppress=true;
        for j=1:numel(reqKeys), controls.(reqKeys{j}).Value=rr.(reqKeys{j}); end
        for j=1:numel(proKeys), controls.(proKeys{j}).Value=pp.(proKeys{j}); end
        flow.Value=pp.flow_model; selection.Value=pp.selection;
        suppress=false; markDirty();
    end

    function calculate(~,~)
        try
            [rr,pp]=readForm(); ss=subaru_core('solve',rr,pp);
            for j=1:3
                aa=subaru_plot(plotNames{j},plotTabs(j),rr,pp,ss);
                if j>1
                    axtoolbar(aa,{'rotate','zoomin','zoomout','restoreview'});
                end
            end
            summary.Value=splitlines(string(subaru_core('report',ss)));
            r=rr; p=pp; result=ss; dirty=false;
            slider.Limits=ss.pressure_interval_MPa; slider.Value=ss.point.pc_MPa;
            pcLabel.Text=sprintf('%.4f',slider.Value);
            switch ss.status
                case 'PASS', label='初期条件を満たす'; color=[.086 .529 .416];
                case 'BOUNDARY', label='境界：余裕なし'; color=[.65 .40 .04];
                otherwise, label='初期条件を満たさない'; color=[.72 .20 .17];
            end
            status.Text=sprintf('%s | Pc=%.5f MPa | 平均推力・力積：未判定',label,ss.point.pc_MPa);
            status.FontColor=color; exportButton.Enable='on';
        catch ex
            result=[]; dirty=true; exportButton.Enable='off';
            status.Text='計算エラー：表示中の旧結果は無効です'; status.FontColor=[.72 .20 .17];
            uialert(fig,ex.message,'入力・計算エラー');
        end
    end

    function sliderChanged(~,~)
        controls.manual_pc_MPa.Value=slider.Value;
        selection.Value='manual'; calculate();
    end

    function preset(pc)
        [rr,pp]=subaru_core('defaults');
        if ~isempty(pc), pp.selection='manual'; pp.manual_pc_MPa=pc; end
        setForm(rr,pp); calculate();
    end

    function openCase(~,~)
        [name,folder]=uigetfile('*.json','条件JSONを選択');
        if isequal(name,0), return; end
        try
            data=jsondecode(fileread(fullfile(folder,name)));
            subaru_core('solve',data.requirements,data.profile);
            setForm(data.requirements,data.profile); calculate();
        catch ex, uialert(fig,ex.message,'読み込みエラー'); end
    end

    function saveCase(~,~)
        try
            [rr,pp]=readForm(); subaru_core('solve',rr,pp);
            [name,folder]=uiputfile('*.json','条件を保存','subaru_case.json');
            if isequal(name,0), return; end
            fid=fopen(fullfile(folder,name),'w','n','UTF-8'); assert(fid>=0,'Cannot open JSON');
            cleanup=onCleanup(@()fclose(fid)); %#ok<NASGU>
            fprintf(fid,'%s',jsonencode(struct('requirements',rr,'profile',pp),'PrettyPrint',true));
        catch ex, uialert(fig,ex.message,'保存エラー'); end
    end

    function exportResults(~,~)
        if dirty || isempty(result), return; end
        folder=uigetdir(pwd,'結果の出力先フォルダを選択');
        if isequal(folder,0), return; end
        target=fullfile(folder,['subaru_run_' char(datetime('now','Format','yyyyMMdd_HHmmss_SSS'))]);
        try
            subaru_core('export',target,r,p,result);
            subaru_export_plots(target,r,p,result);
            uialert(fig,['出力先: ' target],'出力完了','Icon','success');
        catch ex, uialert(fig,ex.message,'出力エラー'); end
    end
end

function ax=subaru_transient_plot(kind,parent,s)
% Time-history plots with explicit distinction between assumed and calibrated eta.
delete(parent.Children);d=s.data;b=s.inputs;t=d.time_s;
blue=[.145 .388 .671];green=[.086 .529 .416];red=[.765 .271 .231];amber=[.757 .482 .067];
switch kind
 case 'burn_history'
  tl=tiledlayout(parent,3,2,'Padding','compact','TileSpacing','compact');
  title(tl,'SUBARU quasi-steady burn history | input/example model, not a firing measurement');
  keys={{'tank_MPa','chamber_MPa','exit_MPa'},{'oxidizer_flow_kg_s','fuel_flow_kg_s'},...
   {'oxidizer_used_kg','fuel_used_kg','oxidizer_remaining_kg'},{'port_mm','throat_mm'},{'thrust_N'},{'impulse_Ns'}};
  labels={{'Tank','Chamber','Exit'},{'Oxidizer','Fuel'},{'Oxidizer used','Fuel used','Oxidizer remaining'},...
   {'Port','Throat'},{'Model thrust'},{'Integrated impulse'}};
  titles={'Tank, chamber and exit pressure','Instantaneous mass flow','Cumulative consumption and oxidizer remaining',...
   'Port growth and throat erosion','Thrust history','Integrated impulse'};
  units={'Pressure [MPa abs]','Mass flow [kg/s]','Mass [kg]','Diameter [mm]','Thrust [N]','Impulse [N s]'};
  colors={blue,green,amber};ax=gobjects(1,6);
  for i=1:6
   ax(i)=nexttile(tl);hold(ax(i),'on');grid(ax(i),'on');
   for j=1:numel(keys{i}),plot(ax(i),t,d.(keys{i}{j}),'Color',colors{j},'LineWidth',1.6,'DisplayName',labels{i}{j});end
   xlabel(ax(i),'Time [s]');ylabel(ax(i),units{i});title(ax(i),titles{i});legend(ax(i),'Location','best');
  end
  yline(ax(5),b.target_average_N,':','Color',amber,'DisplayName','Target mean');
  yline(ax(6),b.target_impulse_Ns,'--','Color',red,'DisplayName','Target impulse');
 case 'Lstar_eta'
  tl=tiledlayout(parent,2,2,'Padding','compact','TileSpacing','compact');ax=gobjects(1,4);
  if isempty(s.eta_curve),tag='Constant input assumption';else,tag='Supplied calibration curve';end
  title(tl,['L* and c* efficiency | ' tag ' | not an independently predicted efficiency']);
  for i=1:4,ax(i)=nexttile(tl);hold(ax(i),'on');grid(ax(i),'on');end
  a=ax(1);plot(a,t,d.Lstar_m,'Color',blue,'LineWidth',1.7,'DisplayName','Vc / At');
  yline(a,b.lstar_min_m,'--','Color',red,'DisplayName','Input L* minimum');
  xlabel(a,'Time [s]');ylabel(a,'L* [m]');title(a,'Characteristic chamber length');legend(a,'Location','best');
  a=ax(2);plot(a,t,d.eta_cstar,'Color',green,'LineWidth',1.7,'DisplayName',tag);
  xlabel(a,'Time [s]');ylabel(a,'c* efficiency [-]');title(a,'Efficiency used by the model');legend(a,'Location','best');
  if isempty(s.eta_curve),ylim(a,[max(0,b.eta_cstar-.12) min(1.05,b.eta_cstar+.12)]);end
  a=ax(3);plot(a,t,d.cstar_theory_m_s,'Color',blue,'DisplayName','Theoretical c* (input/table)');
  plot(a,t,d.cstar_effective_m_s,'Color',green,'DisplayName','Effective c* = eta x theoretical c*');
  xlabel(a,'Time [s]');ylabel(a,'Characteristic velocity [m/s]');title(a,'Theoretical and effective c*');legend(a,'Location','best');
  a=ax(4);
  if ~isempty(s.eta_curve),plot(a,s.eta_curve(:,1),s.eta_curve(:,2),'o--','Color',amber,'DisplayName','Supplied L* / eta points');end
  scatter(a,d.Lstar_m,d.eta_cstar,12,t,'filled','DisplayName','Burn trajectory (model)');cb=colorbar(a);cb.Label.String='Time [s]';
  xlabel(a,'L* [m]');ylabel(a,'c* efficiency [-]');
  if isempty(s.eta_curve),title(a,'L* versus efficiency | no empirical law inferred');ylim(a,[max(0,b.eta_cstar-.12) min(1.05,b.eta_cstar+.12)]);
  else,title(a,'L* versus efficiency | calibration applied');end
  legend(a,'Location','best');
 case 'Lstar_eta_3d'
  ax=axes('Parent',parent);hold(ax,'on');grid(ax,'on');
  plot3(ax,t,d.Lstar_m,d.eta_cstar,'Color',blue);
  scatter3(ax,t,d.Lstar_m,d.eta_cstar,14,d.oxidizer_flow_kg_s,'filled');
  cb=colorbar(ax);cb.Label.String='Oxidizer mass flow [kg/s]';
  xlabel(ax,'Time [s]');ylabel(ax,'L* [m]');zlabel(ax,'c* efficiency [-]');
  title(ax,{'Time / L* / efficiency trajectory','Efficiency from an input assumption or supplied calibration'});view(ax,-125,25);
 otherwise,error('Unknown plot');
end
end

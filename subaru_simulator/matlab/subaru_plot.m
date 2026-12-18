function ax = subaru_plot(kind,parent,r,p,s)
% SUBARU_PLOT Reusable 2D and 3D views, suitable for a figure or uitab parent.
% Plot labels use English to avoid dependence on Japanese graphics fonts.
delete(parent.Children);
blue=[.145 .388 .671]; green=[.086 .529 .416]; red=[.765 .271 .231]; amber=[.757 .482 .067];
pc=linspace(s.pressure_interval_MPa(1),s.pressure_interval_MPa(2),601);
e=subaru_core('evaluate',r,p,pc); x=s.point;
switch kind
    case 'comparison_2d'
        tl=tiledlayout(parent,2,2,'Padding','compact','TileSpacing','compact');
        title(tl,'SUBARU initial state | green shading = feasible initial conditions');
        ax=gobjects(1,4);
        for i=1:4, ax(i)=nexttile(tl); hold(ax(i),'on'); grid(ax(i),'on'); end
        a=ax(1);
        plot(a,pc,e.oxidizer_kg_s,'Color',blue,'LineWidth',1.8,'DisplayName','Model oxidizer flow');
        plot(a,pc,e.required_ox_kg_s,'--','Color',red,'LineWidth',1.5,'DisplayName','Required thrust boundary');
        plot(a,pc,e.diameter_flow_kg_s,'-.','Color',amber,'LineWidth',1.5,'DisplayName','Minimum throat boundary');
        scatter(a,x.pc_MPa,x.oxidizer_kg_s,35,blue,'filled','HandleVisibility','off');
        ylabel(a,'Oxidizer flow [kg/s]'); title(a,'Flow comparison'); legend(a,'Location','best');
        a=ax(2);
        plot(a,pc,e.throat_mm,'Color',blue,'LineWidth',1.8,'DisplayName','Calculated throat');
        yline(a,r.throat_min_mm,'--','Color',red,'DisplayName','Minimum diameter');
        scatter(a,x.pc_MPa,x.throat_mm,35,blue,'filled','HandleVisibility','off');
        ylabel(a,'Throat diameter [mm]'); title(a,'Diameter comparison'); legend(a,'Location','best');
        a=ax(3);
        plot(a,pc,e.thrust_N,'Color',blue,'LineWidth',1.8,'DisplayName','Initial model thrust');
        yline(a,r.required_thrust_N,'--','Color',red,'DisplayName','Required INITIAL thrust');
        yline(a,r.average_thrust_N,':','Color',amber,'DisplayName','Target mean (not predicted)');
        ylabel(a,'Thrust [N]'); title(a,'Initial thrust, not a burn history'); legend(a,'Location','best');
        for i=1:3
            a=ax(i); xlabel(a,'Pc [MPa]'); xlim(a,s.pressure_interval_MPa);
            xline(a,x.pc_MPa,':','Color',[.1 .17 .26],'HandleVisibility','off');
            yl=ylim(a);
            for j=1:size(s.feasible_intervals_MPa,1)
                v=s.feasible_intervals_MPa(j,:);
                h=patch(a,[v(1) v(2) v(2) v(1)],[yl(1) yl(1) yl(2) yl(2)],green,...
                    'FaceAlpha',.09,'EdgeColor','none','HandleVisibility','off');
                uistack(h,'bottom');
            end
        end
        a=ax(4); ratios=[x.oxidizer_kg_s/x.required_ox_kg_s,x.throat_mm/r.throat_min_mm];
        b=barh(a,1:2,ratios,'FaceColor','flat');
        colors=repmat(green,2,1);
        for i=1:2
            if ratios(i)<1-1e-9, colors(i,:)=red; elseif ratios(i)<1.00001, colors(i,:)=amber; end
        end
        b.CData=colors;
        a.YTick=1:2; a.YTickLabel={'Flow / required','Diameter / minimum'};
        xline(a,1,'--','Color',red,'HandleVisibility','off');
        xlim(a,[0 max(1.35,max(ratios)*1.25)]);
        for i=1:2, text(a,ratios(i)+.02,i,sprintf('%.5f',ratios(i)),'VerticalAlignment','middle'); end
        xlabel(a,'Dimensionless ratio'); title(a,sprintf('Pc %.4f MPa | %s',x.pc_MPa,s.status));
    case 'design_space_3d'
        ax=axes('Parent',parent); hold(ax,'on'); grid(ax,'on');
        pc=linspace(s.pressure_interval_MPa(1),s.pressure_interval_MPa(2),95);
        e=subaru_core('evaluate',r,p,pc);
        qmax=max([e.available_ox_kg_s e.required_ox_kg_s e.diameter_flow_kg_s])*1.25;
        q=linspace(max(qmax/160,1e-7),qmax,85);
        [xx,yy]=meshgrid(pc,q); d=subaru_core('evaluate',r,p,xx,yy);
        ok=yy<=d.available_ox_kg_s & yy>=d.required_ox_kg_s & d.throat_mm>=r.throat_min_mm;
        colors=zeros([size(xx) 3]);
        for i=1:3, colors(:,:,i)=blue(i)+(green(i)-blue(i))*double(ok); end
        surf(ax,xx,yy,d.throat_mm,colors,'EdgeColor','none','FaceAlpha',.62,'HandleVisibility','off');
        values={e.available_ox_kg_s,e.required_ox_kg_s,e.diameter_flow_kg_s};
        cc={blue,red,amber}; labels={'Available oxidizer','Required thrust boundary','Minimum throat boundary'};
        for i=1:3
            d=subaru_core('evaluate',r,p,pc,values{i});
            plot3(ax,pc,values{i},d.throat_mm,'Color',cc{i},'LineWidth',2.2,'DisplayName',labels{i});
        end
        scatter3(ax,x.pc_MPa,x.oxidizer_kg_s,x.throat_mm,65,[.1 .17 .26],'filled','DisplayName','Selected state');
        xlabel(ax,'Pc [MPa]'); ylabel(ax,'Oxidizer flow [kg/s]'); zlabel(ax,'Throat diameter [mm]');
        title(ax,{'3D design space | green = feasible initial designs','Different points are different initial designs, not burn times'});
        legend(ax,'Location','northwest'); view(ax,-125,25);
    case 'throat_comparison_3d'
        ax=axes('Parent',parent); hold(ax,'on'); grid(ax,'on');
        theta=linspace(0,2*pi,100); len=r.throat_min_mm*.65;
        [zz,tt]=meshgrid(linspace(0,len,10),theta);
        radius=x.throat_mm/2; rr=r.throat_min_mm/2;
        surf(ax,radius*cos(tt),radius*sin(tt),zz,'FaceColor',blue,'FaceAlpha',.48,'EdgeColor','none','HandleVisibility','off');
        for z=[0 len]
            plot3(ax,rr*cos(theta),rr*sin(theta),ones(size(theta))*z,'--','Color',red,'LineWidth',2,'HandleVisibility','off');
            plot3(ax,radius*cos(theta),radius*sin(theta),ones(size(theta))*z,'Color',blue,'LineWidth',2,'HandleVisibility','off');
        end
        for t=linspace(0,2*pi,11)
            plot3(ax,[rr*cos(t) rr*cos(t)],[rr*sin(t) rr*sin(t)],[0 len],'--','Color',red,'HandleVisibility','off');
        end
        plot3(ax,nan,nan,nan,'Color',blue,'LineWidth',2,'DisplayName',sprintf('Calculated %.4f mm',x.throat_mm));
        plot3(ax,nan,nan,nan,'--','Color',red,'LineWidth',2,'DisplayName',sprintf('Minimum %.4f mm',r.throat_min_mm));
        lim=max(x.throat_mm,r.throat_min_mm)*.65;
        xlim(ax,[-lim lim]); ylim(ax,[-lim lim]); zlim(ax,[0 len]); daspect(ax,[1 1 1]);
        xlabel(ax,'x [mm]'); ylabel(ax,'y [mm]'); zlabel(ax,'Illustrative length [mm]');
        title(ax,{'Coaxial diameter comparison (equal x/y scale)','Length arbitrary; not a nozzle construction drawing'});
        legend(ax,'Location','northwest'); view(ax,-50,30);
    otherwise
        error('SUBARU:Plot','Unknown view');
end
end

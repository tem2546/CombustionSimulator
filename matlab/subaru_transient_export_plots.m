function subaru_transient_export_plots(folder,s)
if ~isfolder(folder),mkdir(folder);end
names={'burn_history','Lstar_eta','Lstar_eta_3d'};
for i=1:3
 f=figure('Visible','off','Color','w','Position',[50 50 1350 960]);cleanup=onCleanup(@()close(f));
 subaru_transient_plot(names{i},f,s);print(f,fullfile(folder,[names{i} '.png']),'-dpng','-r160');clear cleanup;
end
end

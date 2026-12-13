function subaru_export_plots(folder,r,p,s)
% Export using a regular hidden figure; does not print a uifigure.
if ~isfolder(folder), mkdir(folder); end
names={'comparison_2d','design_space_3d','throat_comparison_3d'};
for i=1:numel(names)
    f=figure('Visible','off','Color','w','Position',[50 50 1250 820]);
    cleanup=onCleanup(@()close(f));
    subaru_plot(names{i},f,r,p,s);
    print(f,fullfile(folder,[names{i} '.png']),'-dpng','-r160');
    clear cleanup;
end
end

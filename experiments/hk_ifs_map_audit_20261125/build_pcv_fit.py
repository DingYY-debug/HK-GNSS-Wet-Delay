from pathlib import Path
p=Path(__file__).resolve().parent
s=(p.parent/'hk_ifs_4b/fit_maps.m').read_text(encoding='utf8').split('ev=eig(')[0]
for a,b in [
('function fit_maps','function fit_pcv'),("p=fileparts(mfilename('fullpath'));","out=fileparts(mfilename('fullpath'));p=fullfile(out,'..','hk_ifs_4b');"),('rhs=zeros(k,4); daily=zeros(14,6)','rhs=zeros(k,5); daily=zeros(14,7)'),
("string(fullfile(p,sprintf('day%02d_kinematic_0',d)))];","string(fullfile(p,sprintf('day%02d_kinematic_0',d))),string(fullfile(out,sprintf('pcv%02d_fixed',d)))];"),('cell(1,4)','cell(1,5)'),('for j=1:4','for j=1:5'),('for j=2:4','for j=2:5'),('zeros(numel(common),4)','zeros(numel(common),5)'),('daily(d,5:6)','daily(d,6:7)')]:
    assert a in s,a
    s=s.replace(a,b)
s+="""
ev=eig(full((G+G')/2));assert(min(ev)>max(ev)*1e-11);
beta=G\\rhs;old=readmatrix(fullfile(p,'R3F.txt'));assert(isequal(cells,old(:,1)));
writematrix([cells beta(:,5)],fullfile(out,'pcv_map.txt'),'Delimiter','tab');
summary=table(sum(daily(:,7)),k,rms(beta(:,3)-old(:,2)),rms(beta(:,5)-beta(:,3)),max(abs(beta(:,5)-beta(:,3))),rms(beta(:,5)),norm(G*beta-rhs,'fro')/norm(rhs,'fro'),...
 'VariableNames',{'rows','cells','original_rebuild_rms_mm','matched_map_change_rms_mm','matched_map_change_max_mm','new_grid_rms_mm','closure'});
writetable(summary,fullfile(out,'pcv_training_summary.csv'));writematrix(daily,fullfile(out,'pcv_training_rows.csv'));
end
"""
(p/'fit_pcv.m').write_text(s,encoding='utf8')


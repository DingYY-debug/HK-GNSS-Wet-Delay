from pathlib import Path
p=Path(__file__).resolve().parent
s=(p/'fit_pcv.m').read_text(encoding='utf8').split('ev=eig(')[0]
def change(a,b):
    global s
    assert s.count(a)==1,a
    s=s.replace(a,b)
change('function fit_pcv','function fit_robust')
change('for d=1:14',"""seed=readmatrix(fullfile(out,'pcv_map.txt'));assert(isequal(seed(:,1),cells));down=0;
for d=1:14""")
change('S=sparse(ep,(1:n)',"""res=Y(use,5)-B*seed(:,2); weight=min(1,4*sqrt(ri+1./w)./max(abs(res),eps));down=down+nnz(weight<1);
        B=spdiags(sqrt(weight),0,n,n)*B; ty=sqrt(weight).*Y(use,:);
        S=sparse(ep,(1:n)""")
change('B\'*(w.*Y(use,:))-SB\'*((S*Y(use,:))./den)',"B'*(w.*ty)-SB'*((S*ty)./den)")
s+="""
beta=G\\rhs;old=seed(:,2);assert(all(isfinite(beta(:))));
writematrix([cells beta(:,5)],fullfile(out,'robust_map.txt'),'Delimiter','tab');
stats=table(sum(daily(:,7)),down,rms(beta(:,5)-old),norm(G*beta-rhs,'fro')/norm(rhs,'fro'),...
 'VariableNames',{'rows','downweighted','map_change_rms_mm','closure'});writetable(stats,fullfile(out,'robust_training_summary.csv'));
end
"""
(p/'fit_robust.m').write_text(s,encoding='utf8')


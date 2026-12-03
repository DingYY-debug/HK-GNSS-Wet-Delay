"""Reuse the exact common-row selection and covariance from fit_maps.m."""
from pathlib import Path
p=Path(__file__).resolve().parent
f=(p.parent/'hk_ifs_4b/fit_maps.m').read_text(encoding='utf-8')
f=f.split('ev=eig(')[0]
def patch(a,b):
    global f
    assert f.count(a)==1,a
    f=f.replace(a,b)
patch('function fit_maps','function calibrate')
patch("p=fileparts(mfilename('fullpath'));","out=fileparts(mfilename('fullpath'));p=fullfile(out,'..','hk_ifs_4b');")
patch('for d=1:14','GD=cell(14,1); BD=cell(14,1);\nfor d=1:14\n    G=sparse(k,k);rhs=zeros(k,4);')
patch('    end\nend\n','    end\n    GD{d}=G;BD{d}=rhs(:,3);\nend\n')
f+="""
G=sparse(k,k);b=zeros(k,1);
for d=1:14,G=G+GD{d};b=b+BD{d};end
original=readmatrix(fullfile(p,'R3F.txt'));assert(isequal(original(:,1),cells));
maxDiff=max(abs(G\\b-original(:,2)));assert(maxDiff<1e-7);
fold=zeros(14,3);
for d=1:14
    sub=full(G-GD{d}); sub=(sub+sub')/2;
    beta=pinv(sub,max(eig(sub))*1e-11)*(b-BD{d});
    fold(d,:)=[d,beta'*BD{d},beta'*GD{d}*beta];
end
raw=sum(fold(:,2))/sum(fold(:,3));alpha=min(1,max(0,raw));
writematrix([cells alpha*original(:,2)],fullfile(out,'calibrated_map.txt'),'Delimiter','tab');
writetable(array2table(fold,'VariableNames',{'omitted_day','cross_product','predicted_energy'}),fullfile(out,'held_day_folds.csv'));
writetable(table(raw,alpha,maxDiff,sum(daily(:,6)),'VariableNames',{'raw_alpha','alpha','original_rebuild_error_mm','common_rows'}),fullfile(out,'training_calibration.csv'));
end
"""
(p/'calibrate.m').write_text(f,encoding='utf-8')


"""After MATLAB self_test_subaru_transient: python compare_matlab_transient.py [CSV]"""
from pathlib import Path
import csv,sys
import numpy as np
from subaru_transient_core import simulate,BurnInputs
path=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent.parent/'matlab/matlab_transient_validation/burn_history.csv'
with path.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
reference=simulate(BurnInputs())['data']
assert len(rows)==len(reference['time_s']),'Time row counts differ'
for key,values in reference.items():
    candidate=np.array([float(r[key]) for r in rows])
    np.testing.assert_allclose(candidate,values,rtol=1e-7,atol=1e-8,err_msg=key)
print(f'Transient Python / MATLAB parity passed: {len(rows)} rows, {len(reference)} columns.')

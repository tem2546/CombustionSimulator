"""After MATLAB self_test_subaru: python compare_matlab.py ../matlab/matlab_validation.csv"""
import csv
from pathlib import Path
import sys
import numpy as np
from subaru_core import Requirements,Profile,evaluate

path=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent.parent/'matlab'/'matlab_validation.csv'
with path.open(encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
for row in rows:
    e=evaluate(Requirements(),Profile(),float(row['pc_MPa']))
    for key,value in row.items():
        np.testing.assert_allclose(float(value),float(e[key]),rtol=1e-9,atol=1e-10,err_msg=key)
print(f'Python / MATLAB parity passed for {len(rows)} states.')

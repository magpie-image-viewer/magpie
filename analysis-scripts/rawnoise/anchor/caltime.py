# THROWAWAY, retired with the Noise Anchor (rawgate.calibrate and MAGPIE_GATE_CALIB are gone): wall time of rawgate.calibrate (stage 1 headers + stage 2 RAW reads) on the 854 park1 paths, time.perf_counter.
# Usage: caltime.py <merged.csv> <scratch calib.json> <jobs>  -- read only on the raws; writes the scratch calibration file only
import csv, os, sys, time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
os.environ['MAGPIE_GATE_CALIB'] = sys.argv[2]
from field import rawgate

if __name__ == '__main__':
    paths = [r['path'] for r in csv.DictReader(open(sys.argv[1]))]
    with Pool(int(sys.argv[3])) as p:
        for rep in range(2):
            if os.path.exists(sys.argv[2]):
                os.unlink(sys.argv[2])
            t = time.perf_counter()
            s = rawgate.calibrate(paths, p.map, 'park1')
            print('run', rep, 'wall %.2f s' % (time.perf_counter() - t), 'measured', s['measured'], 'ms', s.get('ms'))
        print('\n'.join(rawgate.describe_calibration(s)))
    t = time.perf_counter()
    for x in rawgate.calibrate_plan(paths)['frames'] if False else []:
        pass
    t = time.perf_counter()
    os.unlink(sys.argv[2])
    plan = rawgate.calibrate_plan(paths, map, "park1")
    fr = plan['frames']
    t1 = time.perf_counter()
    res = {x: rawgate.cal_measure(x)[1:] for x in fr}
    print('serial, one process, %d frames: %.2f s (stage 2 only)' % (len(fr), time.perf_counter() - t1))

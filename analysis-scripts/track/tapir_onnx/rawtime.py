"""throwaway: time the raw (no L2 normalise) 256x256 backbone in ncnn: cpu / vulkan fp32 / vulkan fp16, 4 threads; also accuracy vs the fp32 vulkan output"""

import sys, time, numpy as np, ncnn

x = (np.random.default_rng(0).random((3, 256, 256)) * 2 - 1).astype('float32')
ref = None
for vk, fp in ((False, False), (True, False), (True, True)):
    net = ncnn.Net()
    net.opt.use_vulkan_compute = vk
    net.opt.num_threads = 4
    net.opt.use_fp16_packed = net.opt.use_fp16_storage = net.opt.use_fp16_arithmetic = fp
    net.load_param('ncnn/raw_256x256.ncnn.param')
    net.load_model('ncnn/raw_256x256.ncnn.bin')
    ts = []
    for i in range(12):
        ex = net.create_extractor()
        ex.input('in0', ncnn.Mat(x).clone())
        t = time.perf_counter()
        o = np.array(ex.extract('out0')[1])
        ts.append(time.perf_counter() - t)
    if vk and not fp:
        ref = o
    print(
        'vk',
        vk,
        'fp16',
        fp,
        f'{1000 * np.median(ts[2:]):.1f} ms',
        'nan',
        bool(np.isnan(o).any()),
        'maxdiff vs vk fp32',
        None if ref is None else float(np.abs(o - ref).max()),
    )

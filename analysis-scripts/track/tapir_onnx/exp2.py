import sys, torch, time

sys.path.insert(0, 'onnx')
import causal_wrap as cw

torch.set_num_threads(4)
H, W = int(sys.argv[1]), int(sys.argv[2])
import tapnet.torch.utils as U

_o = U.generate_default_resolutions
U.generate_default_resolutions = lambda full, train, *a, **k: _o(
    tuple(int(x) for x in full), tuple(int(x) for x in train), *a, **k
)
m = cw.load()
fr = torch.rand(1, 1, H, W, 3) * 2 - 1
q = torch.tensor([[[0.0, H / 2, W / 2]]])
fq, fs, keys, res = cw.init(m, fr, q)
print('res', res, 'nq', len(fq), 'ns', len(fs), [list(x.shape) for x in fq], [list(x.shape) for x in fs][:6])
step = cw.Step(m, keys, res, len(res), (H, W))
with torch.no_grad():
    ref = step(fr, *fq, *fs)
    names = ['frame'] + [f'q{i}' for i in range(len(fq))] + [f's{i}' for i in range(len(fs))]
    onames = ['tracks', 'occ', 'dist'] + [f'ns{i}' for i in range(len(fs))]
    t = time.time()
    try:
        torch.onnx.export(
            step,
            (fr, *fq, *fs),
            f'onnx/causal_{H}x{W}.onnx',
            opset_version=17,
            dynamo=False,
            input_names=names,
            output_names=onames,
        )
        print('export ok', time.time() - t)
    except Exception as e:
        import traceback

        traceback.print_exc()

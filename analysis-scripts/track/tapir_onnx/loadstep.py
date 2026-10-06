import ncnn

n = ncnn.Net()
n.opt.use_vulkan_compute = False
print("param rc", n.load_param("ncnn/step_256.ncnn.param"))

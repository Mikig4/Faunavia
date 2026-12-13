"""Convert the pinned synthet checkpoint in the current directory. See research/digiscoping-fuoco-e-luce.md."""
import hashlib
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch
from ultralytics.nn.tasks import PoseModel
from ultralytics.nn.modules.block import PSABlock, SPPF, Bottleneck, C2PSA, C3k2, Attention, DFL, C3k
from ultralytics.nn.modules.conv import DWConv, Conv, Concat
from ultralytics.nn.modules.head import Pose
from torch.nn import BatchNorm2d, ModuleList, Identity, MaxPool2d, Sequential, Conv2d, Upsample, SiLU


CHECKPOINT = "ec9e4b80a93eb6e2b21633e2ff2df30c49faa1eb7919dd24345c7dc295b2d1be"
MODULES = [
    PoseModel, PSABlock, SPPF, Bottleneck, C2PSA, C3k2, Attention, DFL, DWConv, Pose, C3k, Conv, Concat,
    BatchNorm2d, ModuleList, Identity, MaxPool2d, Sequential, Conv2d, Upsample, SiLU,
]


def main():
    if hashlib.sha256(Path("eye.pt").read_bytes()).hexdigest() != CHECKPOINT:
        raise ValueError("Unexpected checkpoint. Use the documented revision.")
    torch.set_num_threads(2)
    with torch.serialization.safe_globals(MODULES):
        data = torch.load("eye.pt", map_location="cpu", weights_only=True)
    model = data["model"].float().eval().fuse(verbose=False)
    head = model.model[-1]
    head.export = True
    head.dynamic = False
    head.format = "onnx"
    name = "bird-eye.onnx"
    with torch.no_grad():
        x = torch.zeros(1, 3, 256, 256)
        if tuple(model(x).shape) != (1, 23, 1344):
            raise ValueError("Unexpected pose layout")
        torch.onnx.export(
            model, x, name, opset_version=17, input_names=["images"], output_names=["pose"],
            dynamo=False, verbose=False,
        )
        onnx.checker.check_model(name)
        runtime = ort.InferenceSession(name, providers=["CPUExecutionProvider"])
        image = torch.rand(x.shape, generator=torch.Generator().manual_seed(40))
        reference = model(image).numpy()
        result = runtime.run(["pose"], {"images": image.numpy()})[0]
        np.testing.assert_allclose(result, reference, rtol=2e-4, atol=1e-3)
    print(hashlib.sha256(Path(name).read_bytes()).hexdigest())


if __name__ == "__main__":
    main()

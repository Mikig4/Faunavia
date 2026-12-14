"""Convert Birder ResNet-v2-50 iNat21 (256 px) and its original class order for Faunavia.

Run with a scratch directory containing the pinned checkpoint and IOC archive.
Uses only state tensors, no third-party checkpoint code. The graph implements
pre-activation ResNet-v2 per the Birder v0.7.0 model card (Apache-2.0).
"""
from collections import Counter
import hashlib
from pathlib import Path
import sys
import zipfile

import numpy as np
import onnx
from onnx import helper, numpy_helper
import onnxruntime as ort
import torch
from torch import nn


MODEL_SHA = "2a34cdaa704f56cb231fb3726e35f90439fc6ab757f6578263e07f2c91b72e6a"
IOC_SHA = "fd8b737c63498650f1325ae9a41860040b69e00da97c445d1d655d0608418169"
HERE = Path(__file__).resolve().parent


class Block(nn.Module):
    def __init__(self, source, width, stride):
        super().__init__()
        half = width // 4
        self.block1 = nn.Sequential(
            nn.BatchNorm2d(source), nn.ReLU(),
            nn.Sequential(nn.Conv2d(source, half, 1, bias=False), nn.BatchNorm2d(half), nn.ReLU()),
            nn.Sequential(nn.Conv2d(half, half, 3, stride, 1, bias=False), nn.BatchNorm2d(half), nn.ReLU()),
            nn.Conv2d(half, width, 1, bias=False),
        )
        self.block2 = nn.Conv2d(source, width, 1, stride, bias=False) if source != width else None

    def forward(self, x):
        y = self.block1[1](self.block1[0](x))
        skip = x if self.block2 is None else self.block2(y)
        return self.block1[4](self.block1[3](self.block1[2](y))) + skip


class World(nn.Module):
    def __init__(self):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv2d(3, 64, 7, 2, 3, bias=False), nn.MaxPool2d(3, 2, 1))
        self.body = nn.Sequential()
        source = 64
        for stage, count in enumerate([3, 4, 6, 3]):
            width = 256 << stage
            blocks = [Block(source, width, 2 if stage else 1)]
            blocks.extend(Block(width, width, 1) for _ in range(count - 1))
            self.body.add_module(f"stage{stage + 1}", nn.Sequential(*blocks))
            source = width
        self.features = nn.Sequential(nn.BatchNorm2d(source), nn.ReLU(), nn.AdaptiveAvgPool2d(1), nn.Flatten())
        self.classifier = nn.Linear(source, 10000)

    def forward(self, x):
        return self.classifier(self.features(self.body(self.stem(x))))


def compact(model):
    # Per-channel weight storage. Keep convolution activations in FP32.
    # The 20.48M-weight classifier stays integer in memory, including at inference.
    graph = model.graph
    head = next(n for n in graph.node if n.op_type == "Gemm")
    assert head.input[1] == "classifier.weight"
    unpack = []
    for weight in list(graph.initializer):
        if len(weight.dims) not in (2, 4):
            continue
        data = numpy_helper.to_array(weight)
        scale = np.maximum(1e-12, np.abs(data).max(axis=tuple(range(1, data.ndim)), keepdims=True) / 127)
        quant = np.rint(data / scale).clip(-127, 127).astype(np.int8)
        name = weight.name
        graph.initializer.remove(weight)
        if name == "classifier.weight":
            assert quant.shape == (10000, 2048)
            graph.initializer.extend([
                numpy_helper.from_array((quant.T.astype(np.int16) + 128).astype(np.uint8), "table"),
                numpy_helper.from_array(np.array(128, dtype=np.uint8), "zero"),
                numpy_helper.from_array(scale.reshape(-1), "steps")
            ])
        else:
            graph.initializer.extend([numpy_helper.from_array(quant, name + ".q"),
                                      numpy_helper.from_array(scale, name + ".scale")])
            unpack.extend([helper.make_node("Cast", [name + ".q"], [name + ".fp"], to=onnx.TensorProto.FLOAT),
                           helper.make_node("Mul", [name + ".fp", name + ".scale"], [name])])
    nodes = [n for n in graph.node if n.op_type != "Gemm"]
    nodes.extend([
        helper.make_node("DynamicQuantizeLinear", [head.input[0]], ["values", "step", "origin"]),
        helper.make_node("MatMulInteger", ["values", "table", "origin", "zero"], ["hits"]),
        helper.make_node("Cast", ["hits"], ["scores"], to=onnx.TensorProto.FLOAT),
        helper.make_node("Mul", ["step", "steps"], ["scales"]),
        helper.make_node("Mul", ["scores", "scales"], ["adjusted"]),
        helper.make_node("Add", ["adjusted", head.input[2]], ["logits"]),
    ])
    del graph.node[:]
    graph.node.extend(unpack + nodes)
    onnx.checker.check_model(model)


def labels(root, order):
    ioc = root / "ioc.zip"
    assert hashlib.sha256(ioc.read_bytes()).hexdigest() == IOC_SHA
    with zipfile.ZipFile(ioc) as archive:
        def rows(file):
            for line in archive.read(file).decode("utf-8-sig").splitlines()[1:]:
                yield line.split("\t")
        names = {r[0]: r[5] for r in rows("NameUsage.tsv") if r[4] == "species"}
        italian = {names[r[0]]: r[1].strip() for r in rows("VernacularName.tsv")
                   if len(r) == 3 and r[0] in names and r[2] == "ita" and r[1].strip()}
    for line in (HERE / "world-names-it.tsv").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            key, value = line.split("\t")
            italian[key] = value
    lines, groups, species = [], Counter(), set()
    assert sorted(order.values()) == list(range(10000))
    for label in sorted(order, key=order.get):
        items = label.split("_")
        if items[1] != "Animalia":
            lines.append("?")
            continue
        assert len(items) == 8
        name = " ".join(items[-2:])
        species.add(name)
        groups[items[3]] += 1
        lines.append("\t".join((items[3], name, italian.get(name, name))))
    print(groups, len(species), "names", len(species.intersection(italian)), "Italian")
    print("Combined names", len(species.union({s.split("\t")[0] for s in
          (HERE.parent / "app/src/main/assets/visual-species.txt").read_text(encoding="utf-8").splitlines() if s != "?"})))
    (root / "world-species.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


@torch.no_grad()
def main(root):
    source = root / "resnet_v2_50_inat21-256px.pt"
    if hashlib.sha256(source.read_bytes()).hexdigest() != MODEL_SHA:
        raise ValueError("Unexpected checkpoint")
    checkpoint = torch.load(source, weights_only=True, map_location="cpu")
    labels(root, checkpoint["class_to_idx"])
    if "--labels" in sys.argv:
        return
    torch.set_num_threads(2)
    net = World()
    net.load_state_dict(checkpoint["state"], strict=True)
    net.eval()
    print(checkpoint["rgb_stats"])
    x = torch.zeros(1, 3, 256, 256)
    original, world = root / "original.onnx", root / "world-species.onnx"
    torch.onnx.export(net, x, original, opset_version=17, input_names=["rgb"],
                      output_names=["logits"], dynamo=False)
    model = onnx.load(original)
    compact(model)
    onnx.save(model, world)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    full = ort.InferenceSession(str(original), options, providers=["CPUExecutionProvider"])
    small = ort.InferenceSession(str(world), options, providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(44)
    for _ in range(3):
        sample = rng.normal(size=x.shape).astype("float32")
        output = net(torch.from_numpy(sample)).numpy()
        fp = full.run(None, {"rgb": sample})[0]
        compressed = small.run(None, {"rgb": sample})[0]
        np.testing.assert_allclose(fp, output, rtol=2e-4, atol=1e-4)
        correlation = np.corrcoef(fp[0], compressed[0])[0, 1]
        print("logit correlation", correlation)
        assert correlation > .97
    print(hashlib.sha256(world.read_bytes()).hexdigest())


if __name__ == "__main__":
    main(Path(sys.argv[1]))

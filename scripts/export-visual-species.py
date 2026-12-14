"""Convert the pinned Birder RegNet-Y EU checkpoint to static ONNX (no model code from the checkpoint)."""
import hashlib
from pathlib import Path
import re
import unicodedata
import zipfile

import numpy as np
import onnx
from onnx import helper, numpy_helper
import onnxruntime as ort
import torch
from torchvision.models import regnet_y_1_6gf

CHECKPOINT = "a984384cbdd41d47ec179b24b49b3a9f097cc71d120caea27c2cce15b0499287"


# IOC 15.2, https://doi.org/10.14344/IOC.ML.15.2 (GBIF archive, CC BY 4.0).
IOC_SHA = "fd8b737c63498650f1325ae9a41860040b69e00da97c445d1d655d0608418169"
# Older vernacular names in this particular model. Do not guess which side of a
# recent split is actually in a photo. Keep coarse labels in the original taxonomy.
PREVIOUS_NAMES = {
    "Arctic redpoll": "Acanthis hornemanni",
    "Asian crimson-winged finch": "Rhodopechys sanguineus",
    "Barn owl": "Tyto alba",
    "Brant": "Branta bernicla",
    "Buff-bellied pipit": "Anthus rubescens",
    "Cattle egret": "Ardea ibis",
    "Common chaffinch": "Fringilla coelebs",
    "Common house martin": "Delichon urbicum",
    "Common raven": "Corvus corax",
    "Common redpoll": "Acanthis flammea",
    "Feral pigeon": "Columba livia",
    "Gray-cheeked thrush": "Catharus minimus",
    "Great bittern": "Botaurus stellaris",
    "Houbara bustard": "Chlamydotis undulata",
    "MacQueens bustard": "Chlamydotis macqueenii",
    "Northern goshawk": "Astur gentilis",
    "Red-rumped swallow": "Cecropis daurica",
    "Rock martin": "Ptyonoprogne fuligula",
    "Rock pigeon": "Columba livia",
    "Rock pipit": "Anthus petrosus",
    "Spotted nutcracker": "Nucifraga caryocatactes",
    "White-winged redstart": "Phoenicurus erythrogastrus",
}
# Use the scientific name already used by the app's BirdNET 2.4 labels for genus changes.
SYNONYMS = {
    "Anarhynchus alexandrinus": "Charadrius alexandrinus",
    "Anarhynchus leschenaultii": "Charadrius leschenaultii",
    "Anarhynchus mongolus": "Charadrius mongolus",
    "Ardea ibis": "Bubulcus ibis",
    "Astur gentilis": "Accipiter gentilis",
    "Botaurus minutus": "Ixobrychus minutus",
    "Coloeus monedula": "Corvus monedula",
    "Eudromias morinellus": "Charadrius morinellus",
    "Grus virgo": "Anthropoides virgo",
    "Spilopelia senegalensis": "Streptopelia senegalensis",
    "Tachymarptis melba": "Apus melba",
}


def name_key(label):
    return re.sub("[^a-z]", "", unicodedata.normalize("NFKD", label.lower()))


def build_labels(labels):
    source = Path("ioc.zip")
    if hashlib.sha256(source.read_bytes()).hexdigest() != IOC_SHA:
        raise ValueError("Unexpected IOC version")
    english, italian, names = {}, {}, {}
    with zipfile.ZipFile(source) as archive:
        for line in archive.read("NameUsage.tsv").decode("utf-8-sig").splitlines()[1:]:
            row = line.split("\t")
            if row[4] == "species":
                names[row[0]] = row[5]
        for line in archive.read("VernacularName.tsv").decode("utf-8-sig").splitlines()[1:]:
            row = line.split("\t")
            if len(row) != 3 or row[0] not in names or not row[1].strip():
                continue
            if row[2] == "eng":
                english.setdefault(name_key(row[1]), set()).add(names[row[0]])
            if row[2] == "ita":
                italian[names[row[0]]] = row[1].strip()
    lines = []
    for label in labels:
        if label == "Unknown":
            lines.append("?")
            continue
        scientific = PREVIOUS_NAMES.get(label)
        if scientific is None:
            scientific, = english[name_key(label)]
        canonical = SYNONYMS.get(scientific, scientific)
        lines.append(canonical + "\t" + italian.get(scientific, canonical))
    assert len(lines) == 707 and len(set(lines)) == 706
    Path("visual-species.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def torch_name(key):
    # Both implementations use the RegNet-Y 1.6G architecture with default BatchNorm.
    key = re.sub(r"^body\.stage(\d+)\.block\.(\d+)\.", r"trunk_output.block\1.block\1-\2.", key)
    for i, sub in enumerate(("a", "b", "se", "c")):
        key = key.replace(f".f.block.{i}.", f".f.{sub}.")
    return key.replace("classifier.", "fc.")


def compact(proto):
    # Keep activations and biases in FP32. Weights are scaled independently per output channel.
    graph = proto.graph
    head = []
    for weight in list(graph.initializer):
        if len(weight.dims) not in (2, 4):
            continue
        data = numpy_helper.to_array(weight)
        scale = np.abs(data).max(axis=tuple(range(1, data.ndim)), keepdims=True) / 127
        scale[scale == 0] = 1
        quant = np.rint(data / scale).clip(-127, 127).astype(np.int8)
        name = weight.name
        graph.initializer.remove(weight)
        graph.initializer.extend([numpy_helper.from_array(quant, name + ".q"),
                                  numpy_helper.from_array(scale, name + ".scale")])
        head += [helper.make_node("Cast", [name + ".q"], [name + ".fp"], to=onnx.TensorProto.FLOAT),
                 helper.make_node("Mul", [name + ".fp", name + ".scale"], [name])]
    nodes = list(graph.node)
    del graph.node[:]
    graph.node.extend(head + nodes)
    onnx.checker.check_model(proto)


def main():
    source = Path("regnet_y_1_6g_eu-common.pt")
    if hashlib.sha256(source.read_bytes()).hexdigest() != CHECKPOINT:
        raise ValueError("Unexpected checkpoint")
    checkpoint = torch.load(source, map_location="cpu", weights_only=True)
    torch.set_num_threads(2)
    net = regnet_y_1_6gf(num_classes=707)
    net.load_state_dict({torch_name(k): v for k, v in checkpoint["state"].items()}, strict=True)
    net.eval()
    labels = sorted(checkpoint["class_to_idx"], key=checkpoint["class_to_idx"].get)
    build_labels(labels)
    print(checkpoint["rgb_stats"])
    with torch.no_grad():
        x = torch.zeros(1, 3, 256, 256)
        torch.onnx.export(net, x, "original.onnx", opset_version=17, input_names=["rgb"],
                          output_names=["logits"], dynamo=False)
        model = onnx.load("original.onnx")
        compact(model)
        onnx.save(model, "visual-species.onnx")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        full = ort.InferenceSession("original.onnx", options, providers=["CPUExecutionProvider"])
        small = ort.InferenceSession("visual-species.onnx", options, providers=["CPUExecutionProvider"])
        rng = np.random.default_rng(42)
        for _ in range(3):
            sample = rng.normal(size=x.shape).astype("float32")
            output = net(torch.from_numpy(sample)).numpy()
            fp = full.run(None, {"rgb": sample})[0]
            compressed = small.run(None, {"rgb": sample})[0]
            np.testing.assert_allclose(fp, output, rtol=2e-4, atol=1e-4)
            assert np.corrcoef(fp[0], compressed[0])[0, 1] > .97
    print(hashlib.sha256(Path("visual-species.onnx").read_bytes()).hexdigest())


if __name__ == "__main__":
    main()

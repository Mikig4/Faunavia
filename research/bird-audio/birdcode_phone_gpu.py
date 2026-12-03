"""Optional FP32 Intel GPU kernel for BirdCODE's fixed per-class prototypes."""
import numpy as np
import openvino as ov
from openvino import opset13 as ops
import torch


def activate(model):
    """Keep the upstream backbone and run its cosine, frequency max and head in class blocks."""
    encoder = model.encoder
    classes = len(model.labels)
    per_class = encoder.output_dim // classes
    count = 320
    dims = encoder.prototype_vectors.shape[1] + 2
    with torch.inference_mode():
        dummy = torch.zeros(1, 160000)
        mel = encoder.mel_transform(dummy)
        shape = encoder.add_on_layers(encoder.backbone(mel).last_hidden_state).shape
        height, width = shape[-2:]

    protos = ops.parameter([count * per_class, dims], ov.Type.f32, name="prototypes")
    features = ops.parameter([dims, height * width], ov.Type.f32, name="features")
    weights = ops.parameter([count, per_class, 1], ov.Type.f32, name="weights")
    bias = ops.parameter([count, 1], ov.Type.f32, name="bias")
    cosine = ops.relu(ops.divide(ops.matmul(protos, features, False, False), np.float32(64 * 1.01)))
    pooled = ops.reduce_max(ops.reshape(cosine, [count, per_class, height, width], False), [2], False)
    logits = ops.add(ops.reduce_sum(ops.multiply(pooled, weights), [1], False), bias)
    backend = ov.Core().compile_model(ov.Model([logits], [protos, features, weights, bias]), "GPU",
                                      {"INFERENCE_PRECISION_HINT": "f32", "EXECUTION_MODE_HINT": "ACCURACY"})
    kernel = backend.create_infer_request()
    blocks = []
    with torch.inference_mode():
        for start in range(0, classes, count):
            stop = min(start + count, classes)
            actual = stop - start
            vectors = torch.full((count * per_class, dims), 1e-4)
            vectors[:actual * per_class, :-2] = encoder.prototype_vectors[start*per_class:stop*per_class, :, 0, 0]
            norm = torch.sqrt(torch.sum(vectors.square(), dim=1, keepdim=True) + 1e-4)
            vectors.div_(norm + 1e-4)
            w = torch.zeros(count, per_class, 1)
            w[:actual, :, 0] = model.classifier.weight[start:stop].relu()
            b = torch.zeros(count, 1)
            b[:actual, 0] = model.classifier.bias[start:stop]
            blocks.append((vectors.numpy(), w.numpy(), b.numpy(), actual))

    def accelerated(wave):
        assert wave.shape == (1, 160000)
        mel = encoder.mel_transform(wave)
        x = encoder.add_on_layers(encoder.backbone(mel).last_hidden_state)[0]
        x = torch.cat((x, torch.full((2, height, width), 1e-4)), dim=0)
        x = (64 * x / torch.sqrt(torch.sum(x.square(), dim=0, keepdim=True) + 1e-4))
        x = x.reshape(dims, height * width).contiguous().numpy()
        parts = []
        for v, w, b, actual in blocks:
            out = kernel.infer([v, x, w, b], share_inputs=True)[0]
            parts.append(out[:actual])
        return torch.from_numpy(np.concatenate(parts, axis=0).T.copy()[None])

    native = model.forward
    generator = torch.Generator().manual_seed(41037)
    checks = []
    with torch.inference_mode():
        for wave in (torch.randn(1, 160000, generator=generator) * .05, dummy):
            expected = native(wave).sigmoid()
            actual = accelerated(wave).sigmoid()
            difference = float((actual-expected).abs().max())
            disagreement = int(((expected >= .5) != (actual >= .5)).sum())
            if difference > 5e-5 or disagreement:
                raise ValueError(f"GPU verification failed: {difference=} {disagreement=}")
            checks.append(dict(max_probability_error=difference, threshold_disagreements=disagreement,
                               probabilities=expected.numel()))

    def checked_forward(wave):
        values = accelerated(wave)
        # Re-evaluate the whole window in the upstream CPU implementation at an ambiguous boundary.
        if (values.abs() < .00020).any():
            return native(wave)
        return values

    model.forward = checked_forward
    return dict(device="Intel OpenVINO GPU FP32", samples=["seeded noise", "silence"], checks=checks)

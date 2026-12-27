"""Build parameter-free ONNX graphs for the public Kronos-mini client.

Run only when upgrading the pinned models, with onnx==1.17.0 and the lab dependencies.
The graphs point into the original safetensors downloads, not copies of the weights.
"""
import io
import json
import sys
from hashlib import sha256
from pathlib import Path

import onnx
import torch
from onnx import external_data_helper, numpy_helper

from prepare import CACHE, SOURCE, check_code

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "stocks"
FILES = {
    "mini": ("Kronos-mini", "f4e68697d9d5aed55cef5c96aabc3376bcad9f81",
             "a7d5f37e2e9fbd9891f7d7d4f72574512dd1f704fee14223e0a8cd0fbf54197c"),
    "token": ("Kronos-Tokenizer-2k", "26966d0035065a0cae0ebad7af8ece35bc1fb51c",
              "b97ec46b3b72160509e289183eaf7bdf5f0dac5bb9b49522f6d46638a99a8717"),
}


class Stage(torch.nn.Module):
    def __init__(self, net, stage):
        super().__init__()
        self.net = net
        self.stage = stage

    def forward(self, *args):
        if self.stage == "encode":
            return tuple(self.net.encode(args[0], half=True))
        if self.stage == "decode":
            return self.net.decode(args, half=True)[:, -12:, :4]
        if self.stage == "first":
            logits, context = self.net.decode_s1(*args)
            return logits[:, -1], context
        return self.net.decode_s2(*args)[:, -1]


def export(net, source, stage, args, inputs, outputs, dynamic):
    wrapper = Stage(net, stage).eval()
    stream = io.BytesIO()
    torch.onnx.export(wrapper, args, stream, input_names=inputs, output_names=outputs, dynamic_axes=dynamic,
                      opset_version=18, dynamo=False, do_constant_folding=False)
    graph = onnx.load_from_string(stream.getvalue())
    onnx.checker.check_model(graph)
    weights = (CACHE / source[0] / "model.safetensors").read_bytes()
    length = int.from_bytes(weights[:8], "little")
    header = json.loads(weights[8:8+length])
    for t in graph.graph.initializer:
        name = t.name.removeprefix("net.")
        lo, hi = header[name]["data_offsets"]
        offset = 8 + length + lo
        assert numpy_helper.to_array(t).tobytes() == weights[offset:offset+hi-lo]
        external_data_helper.set_external_data(t, "model.safetensors", offset=offset, length=hi-lo)
        t.ClearField("raw_data")
    graph.doc_string = "Kronos, Copyright (c) 2025 ShiYu. MIT. See LICENSE-Kronos.txt"
    raw = graph.SerializeToString()
    if len(raw) > 800_000 or not graph.graph.initializer:
        raise ValueError("Unexpected graph size")
    (OUTPUT / (stage + ".onnx")).write_bytes(raw)
    print(stage, len(raw), len(graph.graph.initializer))
    return sha256(raw).hexdigest()


def main():
    check_code()
    sys.path.insert(0, str(SOURCE))
    from model import Kronos, KronosTokenizer
    torch.set_num_threads(3)
    OUTPUT.mkdir(exist_ok=True)
    manifest = {"models": {}, "graphs": {}}
    for k, (name, rev, digest) in FILES.items():
        path = CACHE / name / "model.safetensors"
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(name)
        manifest["models"][k] = {"name": name, "revision": rev, "sha256": digest}
    tok = KronosTokenizer.from_pretrained(str(CACHE / FILES["token"][0])).eval()
    model = Kronos.from_pretrained(str(CACHE / FILES["mini"][0])).eval()
    ids = torch.ones((2, 40), dtype=torch.long)
    all_ids = torch.ones((2, 52), dtype=torch.long)
    shape = {0: "paths", 1: "steps"}
    many = {0: "paths"}
    graphs = manifest["graphs"]
    graphs["encode"] = export(tok, FILES["token"], "encode", (torch.zeros(1, 40, 6),), ["x"], ["a", "b"], {})
    graphs["decode"] = export(tok, FILES["token"], "decode", (all_ids, all_ids.clone()), ["a", "b"], ["price"],
                              {"a": many, "b": many, "price": many})
    graphs["first"] = export(model, FILES["mini"], "first", (ids, ids.clone(), torch.ones(2, 40, 5)),
                             ["a", "b", "stamp"], ["logits", "ctx"],
                             {"a": shape, "b": shape, "stamp": shape, "logits": many, "ctx": shape})
    graphs["second"] = export(model, FILES["mini"], "second", (torch.zeros(2, 40, 256), ids[:, :1]),
                              ["ctx", "pick"], ["logits"], {"ctx": shape, "pick": many, "logits": many})
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
    (OUTPUT / "LICENSE-Kronos.txt").write_bytes((SOURCE / "LICENSE").read_bytes())


if __name__ == "__main__":
    main()

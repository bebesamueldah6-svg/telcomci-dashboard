"""Allège intfloat/multilingual-e5-small (licence MIT) pour l'Assistant RH.

    pip install onnx onnxruntime "tokenizers<0.23" wordfreq
    python outils/alleger_modele.py model.onnx tokenizer.json dashboard/modele_e5

1. vocabulaire réduit aux morceaux de mots utiles en français et en anglais (tout texte reste lisible, découpé plus finement) ;
2. poids en entiers 8 bits, plage réduite pour donner le même résultat sur les processeurs sans AVX-512 VNNI.
Fichiers d'entrée : dossier « onnx » du modèle sur Hugging Face.
"""
import json
import sys
import unicodedata
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic
from tokenizers import Tokenizer
from wordfreq import top_n_list

source, tokeniseur, sortie = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sortie.mkdir(parents=True, exist_ok=True)
t = Tokenizer.from_file(str(tokeniseur))
mots = top_n_list("fr", 60000) + top_n_list("en", 15000)
sans_accent = ["".join(c for c in unicodedata.normalize("NFD", m) if unicodedata.category(c) != "Mn") for m in mots]
config = json.loads(tokeniseur.read_text(encoding="utf-8"))
vocab = config["model"]["vocab"]
garder = {i for e in t.encode_batch(mots + sans_accent + [m.capitalize() for m in mots[:20000]] + ["query: "]) for i in e.ids}
garder |= {i for i, (p, _) in enumerate(vocab) if len(p) == 1 and ord(p) < 0x250}            # toutes les lettres latines, chiffres, signes
garder |= {x["id"] for x in config["added_tokens"] if x["id"] < len(vocab)} | set(range(5))
ordre = sorted(garder)
nouveau = {a: n for n, a in enumerate(ordre)}

config["model"]["vocab"] = [vocab[i] for i in ordre]
config["model"]["unk_id"] = nouveau[config["model"]["unk_id"]]
config["added_tokens"] = [{**x, "id": nouveau[x["id"]]} for x in config["added_tokens"] if x["id"] in nouveau]
for x in config["post_processor"].get("special_tokens", {}).values():
    x["ids"] = [nouveau[i] for i in x["ids"]]
config["padding"] = config["truncation"] = None
(sortie / "tokenizer.json").write_text(json.dumps(config, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

m = onnx.load(str(source))
n = 0
for w in m.graph.initializer:
    if len(w.dims) == 2 and w.dims[0] >= len(vocab) and w.dims[1] == 384:
        w.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(w)[np.array(ordre)], w.name))
        n += 1
assert n == 1, n
reduit = sortie / "tmp.onnx"
onnx.save(m, str(reduit))
quantize_dynamic(str(reduit), str(sortie / "model.onnx"), weight_type=QuantType.QInt8, per_channel=True, reduce_range=True)
reduit.unlink()
print(f"{len(ordre)} morceaux de mots sur {len(vocab)} ; modèle {(sortie / 'model.onnx').stat().st_size / 1e6:.0f} Mo")

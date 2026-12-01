"""Convert one MiniFASNet ONNX model to a float32 LiteRT (.tflite) file with onnx2tf.

All network access is blocked before any conversion tool is imported (onnx2tf would
otherwise download a sample image set from the internet for its self-check).

Usage, from the folder that holds models/<name>.onnx:
    python -I convert.py MiniFASNetV2
    python -I convert.py MiniFASNetV1SE
Result: out/<name>/<name>_float32.tflite (onnx2tf also writes a float16 file and a
SavedModel there; they are not used).
"""
import os
import socket


def _no_network(*args, **kwargs):
    raise OSError("network access is blocked during the conversion")


socket.socket.connect = _no_network
socket.socket.connect_ex = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network
for _var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
    os.environ[_var] = "http://127.0.0.1:9"  # a closed local port
for _var in ("NO_PROXY", "no_proxy"):
    os.environ.pop(_var, None)

import hashlib  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

# SHA-256 of the unmodified upstream ONNX files and of the expected results.
ONNX_SHA256 = {
    "MiniFASNetV2": "b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907",
    "MiniFASNetV1SE": "ebab7f90c7833fbccd46d3a555410e78d969db5438e169b6524be444862b3676",
}
TFLITE_SHA256 = {
    "MiniFASNetV2": "895b6c1eed51a91590be893911ef96c832f122f224583f62af1fa15f8ab9a6f6",
    "MiniFASNetV1SE": "4978ad69a0e55ef037fab6f7dac70e4e58dc94bc6647202dd50ce751357450a2",
}
# onnx2tf loads this file from the current folder for its self-check, and downloads
# it when it is missing. A local file of seeded random numbers replaces it; it only
# feeds the ONNX-vs-TensorFlow check and does not change the converted model.
CALIBRATION = "calibration_image_sample_data_20x128x128x3_float32.npy"


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


name = sys.argv[1]
if name not in ONNX_SHA256:
    sys.exit(f"unknown model {name!r}; expected one of {sorted(ONNX_SHA256)}")
source = f"models/{name}.onnx"
if sha256(source) != ONNX_SHA256[name]:
    sys.exit(f"{source} is not the original upstream file (SHA-256 differs)")
# onnx2tf rewrites its input file in place, so it gets a copy.
work = f"work/{name}.onnx"
os.makedirs("work", exist_ok=True)
shutil.copyfile(source, work)

if not os.path.isfile(CALIBRATION):
    np.save(CALIBRATION, np.random.default_rng(0).random((20, 128, 128, 3), dtype=np.float32))

import onnx2tf  # noqa: E402

onnx2tf.convert(
    input_onnx_file_path=work,
    output_folder_path=f"out/{name}",
    batch_size=1,
    copy_onnx_input_output_names_to_tflite=True,
    non_verbose=True,
    # onnx-simplifier would run as a separate process, outside the network block above.
    # It does not change these models (same .tflite bytes with or without it), so it is
    # switched off, which also makes the result independent of PATH.
    not_use_onnxsim=True,
    check_onnx_tf_outputs_elementwise_close_full=True,
)

result = f"out/{name}/{name}_float32.tflite"
digest = sha256(result)
print(f"{digest}  {result}")
if digest != TFLITE_SHA256[name]:
    sys.exit("SHA-256 differs from the expected value")
print("SHA-256 matches the expected value")

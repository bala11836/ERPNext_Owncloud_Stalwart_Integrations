# MiniFASNet V2 and V1SE as float32 LiteRT files

The live-face check ("is this a real face, or a photo or a screen?") uses two small MiniFASNet models. The server
runs them as ONNX files (pinned in [`../../face-models.json`](../../face-models.json)). The phone app runs the
**same weights** converted to LiteRT (TensorFlow Lite) format. This folder holds those two converted files, the
exact script and tool versions that made them, and the evidence that they give the same answers as the ONNX files.

The files are not yet listed in `face-models.json`. That entry is added after an independent rebuild has
confirmed the checksums below.

## Files

| File | Bytes | SHA-256 |
|:--|--:|:--|
| `MiniFASNetV2_float32.tflite` | 1,751,068 | `895b6c1eed51a91590be893911ef96c832f122f224583f62af1fa15f8ab9a6f6` |
| `MiniFASNetV1SE_float32.tflite` | 1,749,752 | `4978ad69a0e55ef037fab6f7dac70e4e58dc94bc6647202dd50ce751357450a2` |
| `SHA256SUMS` | | the two lines above, for `sha256sum -c SHA256SUMS` |
| `convert.py` | | the conversion, with all network access blocked |
| `requirements.txt` | | exact versions, with hashes, of the converter and everything it imports |
| `LICENSE` | | the Apache License 2.0 text that covers the weights |

They were converted from these unmodified ONNX files (the same pins as in `face-models.json`):

| Source file | SHA-256 |
|:--|:--|
| `MiniFASNetV2.onnx` | `b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907` |
| `MiniFASNetV1SE.onnx` | `ebab7f90c7833fbccd46d3a555410e78d969db5438e169b6524be444862b3676` |

## Source and licence

- **Model and weights:** MiniFASNet V2 and V1SE from Silent-Face-Anti-Spoofing by Minivision
  (`minivision-ai/Silent-Face-Anti-Spoofing` on GitHub), Apache License 2.0.
- **ONNX files:** the export by `yakhyo/face-anti-spoofing` on GitHub, release `weights`, Apache License 2.0. The
  licence file pinned in `face-models.json` (`LICENSE.minifasnet`, SHA-256 `c71d239d...0ab4`) has the same checksum
  as the standard, unmodified Apache License 2.0 text, so there are no extra terms. `LICENSE` in this folder is
  that same text (same SHA-256).
- **These .tflite files** are a format conversion of those weights and stay under Apache-2.0. Ship that licence
  with the app's notices, as for the ONNX files. The conversion tools (onnx2tf, TensorFlow, LiteRT, ONNX,
  ONNX Runtime) are build tools only and are listed in `docs/open-source.md`. The training data is not published (see `docs/decisions.md`).

## Input and output

| | Shape and type | Meaning |
|:--|:--|:--|
| Input `input` | `[1, 80, 80, 3]` float32, **NHWC** | the 80x80 face crop in **B, G, R** order, raw pixel values **0..255** (no scaling, no mean, no channel swap). The ONNX file takes the same values in NCHW order `[1, 3, 80, 80]`. |
| Output `Identity` | `[1, 3]` float32 | logits. Apply softmax; **index 1 = live**. |

The tensor names are onnx2tf's own: input `input`, output `Identity` (the ONNX file calls its output `output`). The
files have no signature, so read the tensors by index 0. Each model expects its own crop: V2 is used with crop
scale 2.7 and V1SE with 4.0, as on the server.

## How to rebuild

Needs Python 3.11 (the checksums were made with 3.11.3 on Windows x86-64; see "Reproducibility" for other systems).

Build **outside the repository checkout**, so that no environment or build output can be committed by mistake. The
commands below run from the checkout's root and use a folder next to it, `../minifasnet-build`.

1. Create a fresh virtual environment and install the exact versions. pip refuses any file whose hash is not listed:

   ```
   python3.11 -m venv ../minifasnet-build/conv
   ../minifasnet-build/conv/bin/python -m pip install --require-hashes \
       -r deployment/face-models/minifasnet-litert/requirements.txt
   ```

   (On Windows the interpreter is `conv\Scripts\python.exe`.)

2. Put the two original ONNX files in the working folder's `models/` subfolder. The repository's fetch tool
   downloads every pinned face model (also the larger AuraFace file) and refuses any file whose checksum differs;
   only the two MiniFASNet files are used:

   ```
   python3 tools/fetch_face_models.py --output ../minifasnet-build/models
   cp deployment/face-models/minifasnet-litert/convert.py ../minifasnet-build/
   ```

3. Run the conversion from the working folder, once per model. The script blocks all network access before it
   imports any conversion library, and refuses an ONNX file whose checksum differs from the pin:

   ```
   cd ../minifasnet-build
   conv/bin/python -I convert.py MiniFASNetV2
   conv/bin/python -I convert.py MiniFASNetV1SE
   ```

   Each run takes about a minute and ends with the file's SHA-256 and `SHA-256 matches the expected value` (or exits
   with an error if it does not match). The results are `out/<model>/<model>_float32.tflite`. onnx2tf also writes a
   float16 file and a SavedModel there; they are not used.

4. Compare with this folder: `sha256sum out/*/*_float32.tflite` against `SHA256SUMS`.

What `convert.py` takes care of, so the steps above stay simple:

- **No downloads.** onnx2tf's self-check downloads a sample image set from GitHub when a file named
  `calibration_image_sample_data_20x128x128x3_float32.npy` is missing from the current folder. That set could show
  real people, so it must not be fetched. The script first replaces `socket.connect`, `connect_ex`,
  `create_connection` and `getaddrinfo` with functions that raise, and points `HTTP_PROXY` / `HTTPS_PROXY` at a
  closed local port. It then writes a file of that name containing seeded random numbers (`numpy` `default_rng(0)`).
  The file is used only for onnx2tf's check that ONNX and TensorFlow agree. It does not change the converted model:
  a run with different random content gave the same bytes.
- **The input file is not changed.** onnx2tf rewrites the ONNX file it is given (it adds names to the operations),
  so the script converts a copy in `work/`, checks the SHA-256 of that copy, and leaves `models/` untouched. It also
  deletes `out/<model>/` first, so an old result is never reported.
- **No other programs.** onnx2tf can start other programs, which the network block does not cover:
  onnx-simplifier when it is on `PATH`, and `flatc` plus `curl` (which downloads a schema) when
  `copy_onnx_input_output_names_to_tflite` is on and `flatc` is installed. The script switches both features off
  (`not_use_onnxsim=True`, `copy_onnx_input_output_names_to_tflite=False`). It also replaces `subprocess.Popen` with a
  class that raises, before it imports onnx2tf, so starting any program fails, also during the import. (A class,
  not a function: Python's own `asyncio` subclasses `Popen` when TensorFlow imports it.) A test run that logged every attempt
  recorded none. The original conversion ran without onnx-simplifier and without `flatc` on `PATH`, so both settings
  give the same bytes as the published files.
- Everything else is the original call: `batch_size=1` and `check_onnx_tf_outputs_elementwise_close_full=True`
  (onnx2tf compares every intermediate tensor with ONNX Runtime; all of them matched).

## Reproducibility

The conversion is **deterministic**. On Windows x86-64 with Python 3.11.3, every rebuild gave exactly the checksums
above:

| Rebuild | Result |
|:--|:--|
| Fresh folder, original ONNX copies, the environment that made the files | identical bytes, both models |
| Fresh folder, a **new** environment installed with `python -m pip install --require-hashes -r requirements.txt` (pip 22.3.1, 1 December 2026) and this `convert.py` | identical bytes, both models |
| onnx-simplifier on `PATH` and switched off | identical bytes |
| Tensor-name copying on (no `flatc` installed) and off | identical bytes |
| A different random calibration file | identical bytes |
| Repeated clean runs (output deleted first) | identical bytes |

The environments before 1 December 2026 were installed with `uv pip install`, which does not apply the upper
bound of a package's `Requires-Python`; it installed `backports-strenum` 1.3.1 (`<3.11`), which pip refuses on 3.11.
`requirements.txt` now pins 1.2.8 (`<4.0`), the version pip accepts; with it the bytes are the same.

The files contain no timestamp or path. Not tested: Linux, macOS or ARM. The converter's output is expected to be the
same there, but this has not been shown. If a rebuild on another system gives a different checksum, the cause is the
platform's build of TensorFlow, not the script, and the numeric check below decides whether the file is acceptable.

## Evidence that the answers do not change

Reference: OpenCV DNN 5.0.0 running the original ONNX files, as the server and the earlier app did. Compared: LiteRT
(`ai-edge-litert` 2.4.1, one thread) running these files on the identical input. A decision is live (0.80 or more),
not live (below 0.30) or unsure (in between). A form is accepted only if it changes **no** decision.

All inputs are synthetic and generated from fixed seeds. No picture of a person was used.

| Test | Inputs | Decisions changed | Largest difference in the live score |
|:--|--:|--:|--:|
| Conversion check, per model: drawn face-like scenes, print-like and screen-like scenes, framed photos, random tensors, and 400 inputs within 0.002 of the 0.30 and 0.80 lines | 3,100 per model, 6,200 in all | **0** | 2.37e-6 (V2) and 2.41e-6 (V1SE) with LiteRT's default XNNPACK kernels; 2.81e-6 and 2.43e-6 with its reference kernels |
| The same, average of both models as the app decides | 2,100 scenes | **0** | 2.14e-6 |
| The app's own test tool: the exact crops the app makes from seeded pictures | 1,050 | **0** | 2.47e-6 |

For scale: ONNX Runtime and OpenCV, two good runtimes running the **same** .onnx file, differ by up to 2.7e-6 on the
same inputs. So the float32 file is as close to OpenCV as another runtime is. It could change a decision only for a
score within about 0.000003 of a line. Scores that close are decided arbitrarily by any runtime, including OpenCV on
different processors.

**Why not float16 or int8.** onnx2tf also makes a float16 file (about 0.9 MB), and TensorFlow's dynamic-range int8
quantisation makes a 0.58 MB file. On the same inputs:

| Form | Decisions changed (V2 / V1SE, of 3,100 each) | Largest difference |
|:--|--:|--:|
| float16 | 100 / 107 (mostly near the lines, a few ordinary inputs) | 0.0071 |
| int8 (dynamic range) | 228-254 / 217-259 (about 40 ordinary inputs per model) | 0.066 to 0.15 |

Both change decisions, and int8 also disagrees with itself by up to 0.15 between LiteRT's two kernel sets. They were
rejected. float32 is the same size as the ONNX file (1.75 MB each).

On the phone, use LiteRT's default CPU path (XNNPACK, float32). Do not enable a GPU delegate, float16 or NPU
acceleration, since those are reduced-precision paths like the rejected forms.

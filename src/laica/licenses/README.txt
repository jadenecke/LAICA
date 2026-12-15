Licences of the components shipped with LAICA
==============================================

Component                         Licence                          File in this folder
--------------------------------  -------------------------------  -----------------------------------------
Python                            PSF-2.0                          Python-PSF-2.0.txt
Qt / PySide6 / shiboken6          LGPL-3.0 (used under LGPL-3.0)   Qt-PySide6-LGPL-3.0.txt, GPL-3.0.txt
rawpy                             MIT                              rawpy-MIT.txt
LibRaw (bundled in rawpy)         LGPL-2.1 or CDDL-1.0 (LGPL-2.1)  LibRaw-LGPL-2.1.txt
Pillow                            MIT-CMU (HPND)                   Pillow-MIT-CMU.txt
NumPy (+ OpenBLAS, LAPACK,        BSD-3-Clause and others;         NumPy-BSD-3-Clause.txt (lists all bundled
  libgfortran)                      libgfortran: GPL-3.0+ with       parts and their licences)
                                    GCC runtime exception 3.1
ExifRead                          BSD-3-Clause                     ExifRead-BSD-3-Clause.txt
Send2Trash                        BSD-3-Clause                     Send2Trash-BSD-3-Clause.txt
platformdirs                      MIT                              platformdirs-MIT.txt
truststore (model download)       MIT                              truststore-MIT.txt
OpenCV                            Apache-2.0                       Apache-2.0.txt, OpenCV-third-party.txt
opencv-python (packaging)         MIT                              opencv-python-MIT.txt
FFmpeg and other libraries        LGPL-2.1 (FFmpeg) and others     OpenCV-third-party.txt
  bundled in the OpenCV wheel
YuNet face detector model         MIT, (c) 2020 Shiqi Yu           YuNet-MIT.txt
  (models/face_detection_yunet_2023mar.onnx, OpenCV model zoo)
SFace face recognition model      Apache-2.0                       Apache-2.0.txt
  (models/face_recognition_sface_2021dec_int8.onnx, OpenCV model zoo, arXiv 2205.12010)
ONNX Runtime (AI models; on the   MIT, (c) Microsoft Corporation     ONNXRuntime-MIT.txt,
  GPU / Neural Engine via Core ML                                    ONNXRuntime-third-party.txt
  on macOS; optional DirectML /
  CUDA on Windows / Linux)
YOLOX-tiny object detector model  Apache-2.0, (c) 2021-2022          Apache-2.0.txt
  (models/object_detection_yolox_tiny.onnx,  Megvii Inc.
  github.com/Megvii-BaseDetection/YOLOX, release 0.1.1rc0, arXiv 2107.08430)
U2-Net-p salient object model     Apache-2.0, (c) Xuebin Qin et al.  Apache-2.0.txt
  (models/salient_u2netp.onnx,      ONNX export: MIT,                rembg-MIT.txt
  github.com/xuebinqin/U-2-Net)     (c) 2020 Daniel Gatis (rembg)
OpenCLIP ViT-B/32 image and text  MIT, (c) 2012-2021 Gabriel         OpenCLIP-MIT.txt
  models (feature 010;              Ilharco et al. (OpenCLIP);
  models/clip_vitb32_image.onnx,    weights trained on DataComp-1B
  models/clip_vitb32_text.onnx,     by LAION / DataComp
  laion/CLIP-ViT-B-32-DataComp.XL-s13B-b90K; 8-bit weights)
  Note: the model card calls deployed use "out of scope" (a research recommendation, not a
  licence term).
CLIP tokeniser vocabulary         MIT, (c) 2021 OpenAI               CLIP-MIT.txt
  (models/clip_bpe_vocab.json)
Florence-2-base caption model     MIT, (c) Microsoft Corporation     Florence2-MIT.txt
  (feature 010; models/florence2_base_vision.onnx, florence2_base_embed.onnx,
  florence2_base_encoder.onnx, florence2_base_decoder.onnx, florence2_vocab.json;
  ONNX export onnx-community/Florence-2-base, int8)

The LGPL libraries (Qt, LibRaw, FFmpeg) are used unmodified as separate shared libraries, as
installed with their Python packages; they can be replaced by the user.

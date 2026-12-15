# GUARDIAN-X AI Model Audit

Audit date: 2026-11-24  
Scope: the complete supplied `S:\GUARDIANX\models` directory and its suitability for the existing Windows/OpenCV CPU application.  
Audit type: static artifact/provenance inspection plus non-destructive load and forward-pass checks where a supported runtime was available.

## Executive decision

Only the supplied **YuNet face detector**, **SFace face embedder**, and **OpenCV HOG person detector** are currently accepted by the application. YuNet and SFace passed CPU forward-pass checks. HOG is the active lightweight person fallback.

The supplied mask and weapon repositories are **not approved for live inference**. The mask model's architecture, preprocessing, and class order are verified, but the HDF5 file cannot be loaded by the current Keras 3 runtime and no successful inference has been demonstrated. The weapon artifact lacks its required label map and license, its SavedModel copy is incomplete, and its documented TensorFlow 1.x runtime is unavailable and incompatible with the project's Python 3.11 environment.

No folder name was treated as proof of model purpose. No supplied model was modified. No replacement model was downloaded. No vendor script, notebook cell, checkpoint deserializer with unrestricted pickle execution, or unknown executable was run.

## Required model status table

| Model | Purpose | Format | Framework | CPU Compatible | Load Test | Inference Test | Status |
|---|---|---|---|---|---|---|---|
| `face_detection_yunet_2023mar.onnx` | Face detection | ONNX | OpenCV Zoo YuNet / OpenCV DNN | Yes | Passed with OpenCV DNN | Passed CPU forward pass; output `[1, 100, 10]`, finite | **Verified; active** |
| `face_recognition_sface_2021dec.onnx` | 128-dimensional face embedding | ONNX | OpenCV Zoo SFace / OpenCV DNN | Yes | Passed with OpenCV DNN | Passed CPU forward pass; output `[1, 128]`, finite | **Verified; active** |
| OpenCV default HOG descriptor | Person bounding boxes | Built-in coefficients / CPU SVM | OpenCV HOG | Yes | Passed | Passed earlier image smoke/benchmark; HOG scores are not probabilities | **Verified fallback; active** |
| Intel `person-detection-retail-0013` | Person bounding boxes | OpenVINO IR XML/BIN | Intel Open Model Zoo / OpenVINO | Supported in principle | Not attempted: XML/BIN are absent | Not attempted | **Unavailable; disabled**; publisher checksum issue recorded in catalog |
| `haarcascade_frontalface_default.xml` in mask repository | Face detection only | OpenCV Haar XML | OpenCV CascadeClassifier | Yes | Passed; classifier not empty | Blank-frame smoke returned zero faces; no accuracy evaluation | **Verified detector; audit only** |
| `densenet121_detection_model.h5` | Mask/no-mask classification | HDF5 / legacy Keras | TensorFlow/Keras 2.3.0-tf DenseNet121 | Supported in principle with a compatible legacy runtime | HDF5 structure/data read passed; Keras 3.13.2 load failed on legacy layer names; temporary name-sanitized retry also failed | **Not passed**; no successful runtime inference | **Contract verified; runtime blocked; disabled** |
| MTCNN `pnet.pt`, `rnet.pt`, `onet.pt` | Face detection and landmarks, **not identity embeddings** | Legacy PyTorch tensor container | PyTorch | Yes | Passed `torch.load(..., weights_only=True)` as tensor-only state dictionaries | Not run; not required by current SFace pipeline | **Verified tensors; not integrated** |
| Weapon `frozen_inference_graph.pb` / checkpoint | Six-class object detection; vendor says firearm classes plus knife | TensorFlow frozen graph / checkpoint / `pipeline.config` | SSD MobileNet v1, TensorFlow Object Detection API | Supported in principle with a compatible runtime | Not attempted: TensorFlow absent and required `gun.pbtxt` absent | **Not attempted** | **Unverified; unavailable; disabled** |
| Weapon `saved_model/saved_model.pb` | Alternate SavedModel copy | TensorFlow SavedModel | TensorFlow | Supported in principle | Not attempted; `variables/` files are absent | Not attempted | **Incomplete; unusable** |
| Catalog candidate `mask_detector.onnx` | Community face-mask classifier | ONNX | Community conversion | Supported in principle | Not attempted: file absent | Not attempted | **Absent; disabled** |
| `models/model_manifest.json` | Runtime approval/provenance gate | JSON | GUARDIAN-X | N/A | Absent | N/A | **Required before optional model activation; absent** |

## Complete directory inventory

The supplied model tree contains **7,774 files** totaling **447,753,299 bytes**.

- No zero-byte files were found.
- No Git LFS pointer files were found.
- `Face-Mask-Detection-master`: 7,683 files, predominantly dataset media and notebook content.
- `facenet-pytorch-master`: 48 files.
- `Weapon-Detection-using-Artificial-Intelligence-main`: 38 files.
- Model root: 5 files.
- Extensions include 7,429 `.jpg`, 178 `.jpeg`, 97 `.png`, 2 `.gif`, 2 `.mp4`, 14 `.py`, 10 `.ipynb`, 3 `.pt`, 2 `.onnx`, 2 `.pb`, 1 `.h5`, and 1 `.xml`.
- The weapon repository also contains a TensorFlow checkpoint data/index/meta set and `pipeline.config`.

Dataset images were counted and hashed as files, but they were not treated as model weights or proof of dataset licensing. Repository scripts/notebooks were inspected as text only.

## Runtime used for this audit

- Windows x64 CPU environment.
- Project Python: 3.11.9.
- OpenCV DNN: CPU backend, OpenCV 4.11 series.
- PyTorch: 2.15.0+cpu.
- Keras used for audit-only compatibility checks: 3.13.2.
- `h5py`: 3.11.0, used for structural/data inspection.
- TensorFlow: not installed.

`h5py` and Keras were installed only in the local audit environment to inspect the supplied legacy artifact. They were **not** added to application runtime requirements and must not be assumed available in deployment.

## Verified active artifacts

### 1. YuNet face detector

- File: `models/face_detection_yunet_2023mar.onnx`
- Size: 232,589 bytes.
- SHA-256: `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`
- Format/architecture: OpenCV Zoo YuNet ONNX face detector.
- CPU backend: OpenCV DNN.
- Output contract: face detection rows shaped `[1, 100, 10]`; bbox, five landmarks, and detection score are decoded by the existing service.
- Load test: passed.
- Forward test: passed on a synthetic CPU input; output was finite.
- Identity behavior: outputs faces only; it does not assign names.
- Catalog license: MIT.

This checksum matches the local `pretrained_catalog.json` entry.

### 2. SFace face recognizer

- File: `models/face_recognition_sface_2021dec.onnx`
- Size: 38,696,353 bytes.
- SHA-256: `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`
- Format/architecture: OpenCV Zoo SFace ONNX embedding model.
- CPU backend: OpenCV DNN.
- Input contract: aligned face crop produced by the YuNet landmarks and OpenCV `FaceRecognizerSF.alignCrop`.
- Output contract: one 128-dimensional embedding per aligned face, shape `[1, 128]`.
- Load test: passed.
- Forward test: passed on a synthetic CPU input; output was finite.
- Identity behavior: similarity to consented gallery embeddings only; no name is inferred from the model itself.
- Catalog license: Apache-2.0.

This checksum matches the local `pretrained_catalog.json` entry.

### 3. OpenCV HOG person detector

- Purpose: person bounding boxes for restricted-zone transition events.
- Source: OpenCV's built-in default HOG descriptor and SVM coefficients.
- Load test: passed.
- Earlier documented smoke/benchmark: mean 175.2 ms, p95 186.7 ms, minimum 125.8 ms, maximum 317.9 ms on the local CPU.
- Output semantics: HOG decision scores, **not calibrated probabilities**.
- Limitations: less robust than modern DNN person detectors, particularly for partial bodies, unusual poses, occlusion, and crowded scenes.
- Current status: active fallback when the verified Intel IR pair is unavailable.

The benchmark values above are historical measurements recorded in `docs/ai_model_report.md`; this static audit did not rerun that benchmark.

## Conditional or unavailable artifacts

### 4. Intel person-detection IR

Catalog identity:

- XML expected size: 571,233 bytes.
- XML catalog SHA-256: `99ad3d4580a0123bef05ff77b6f46ccec16de974d1f5699fb94cd842e3242c6aa641f4977f9a5bb2f0fab42fe51cbb63`.
- BIN expected size: 1,445,734 bytes.
- BIN catalog SHA-256: `a67422e3b5ec76057651d2a0237eab862de00e968c7eef1e5f333849ae64f91900bcd30a23e1b7dbaa07313e358759b9`.
- Input shape: `[1, 3, 320, 544]`, NCHW.
- Class: `person`.
- Catalog license: Apache-2.0.

Neither file is present in the supplied tree. The catalog is explicitly disabled because publisher release metadata checksums did not match XML bytes served by Intel storage when previously checked. The catalog correctly refuses to replace a publisher checksum with an observed hash. No load or inference test is possible from the supplied files. HOG remains active.

### 5. Haar cascade in the mask repository

- File: `models/Face-Mask-Detection-master/haarcascade_frontalface_default.xml`
- Size: 930,126 bytes.
- SHA-256: `a1b5468d67aa6c291f3b1d2bf98181844e4d0433c31d696a2198029e0e94bc7b`
- Load test: passed; classifier is not empty.
- Smoke test: zero detections on a blank frame, as expected.
- Purpose: face localization only.
- Limitation: cannot determine mask status or identity. The application uses YuNet instead.

### 6. DenseNet121 mask classifier HDF5

- File: `models/Face-Mask-Detection-master/densenet121_detection_model.h5`
- Size: 29,324,784 bytes.
- SHA-256: `aef39c9938e7002b1ef9ddc0662549f8cb94a156cda64193e0eb39c17c28b8c9`
- HDF5 backend metadata: `tensorflow`.
- HDF5 Keras version metadata: `2.3.0-tf`.
- Model class metadata: `Model`.
- Input shape: `[null, 224, 224, 3]` (NHWC).
- Structure: 430 layers, 611 datasets.
- Dataset read: 28,174,624 bytes read successfully with `h5py`; no HDF5 read error occurred.
- Architecture: DenseNet121, GlobalAveragePooling2D, Flatten, final `Dense(2, activation="softmax")`.
- Unsafe dynamic/custom layers: no `Lambda`, `PyFunc`, custom-object, or `TFOpLambda` layers were found.

Verified preprocessing and label order from the supplied notebook:

- Training: `ImageDataGenerator(..., rescale=1./255)`.
- Training target size: `(224, 224)`.
- Directory class order: `classes=['no-mask', 'mask']`, categorical mode.
- Live notebook mapping: `{0: 'without_mask', 1: 'with_mask'}`.
- Live notebook preprocessing: OpenCV image resized to `(224, 224)`, divided by `255.0`, reshaped to `(1, 224, 224, 3)`.
- Therefore output index 0 is `no-mask` / `without_mask`; output index 1 is `mask` / `with_mask`.
- Because the notebook passes OpenCV frames directly, input channel order is BGR, with `/255` normalization.

Load failure in current runtime:

```text
TypeError: Argument `name` must be a string and cannot contain character `/`.
Received: name=conv1/conv
```

A temporary audit-only copy outside the project was made and three legacy layer names and corresponding weight-group paths were sanitized. The retry then failed with:

```text
KeyError: Unable to synchronously open object (object 'conv' doesn't exist)
```

The temporary copy was deleted automatically. The source HDF5 was not changed. This proves a current-runtime compatibility problem; it does **not** prove the weights are corrupt, nor does it prove the model can be made operational by an incomplete rename. No successful runtime load or inference is claimed.

Repository provenance:

- README, notebook, and classifier H5 were inspected.
- README license hash: `b433618a982f569dd5ab94ae5d46bd46ffa5e3760bf6332ad30bc340172ff528` (MIT, copyright 2020 Jack Douglas).
- README claims 97% accuracy. This is a vendor claim and was not independently verified.
- Repository text describes a 3,835-image dataset compiled by Chandrika Deb: 1,916 with masks and 1,919 without masks.
- Dataset licensing and representative test conditions were not independently established.

Decision: keep mask inference disabled. A future attempt must use a validated offline conversion in a compatible legacy TensorFlow/Keras environment or a complete, verified HDF5 naming migration, followed by output/class-order tests and an approved ONNX artifact. Do not load this H5 directly with the current Keras 3 runtime.

### 7. MTCNN P/R/O networks

Files under `models/facenet-pytorch-master/facenet-pytorch-master/data/`:

| File | Bytes | SHA-256 | Tensors | Tensor bytes |
|---|---:|---|---:|---:|
| `pnet.pt` | 28,570 | `a2a71925e0b9996a42f63e47efc1ca19043e69558b5c523b978d611dfae49c8f` | 13 | 26,528 |
| `rnet.pt` | 403,147 | `bbb937de72efc9ef83b186c49f5f558467a1d7e3453a8ece0d71a886633f6a86` | 16 | 400,712 |
| `onet.pt` | 1,559,269 | `165bfbe42940416ccfb977545cf0e976d5bf321f67083ae2aaaa5c764280118d` | 21 | 1,556,160 |

Inspection results:

- These are legacy PyTorch serialization containers, not ZIP-based torch archives.
- Static pickle-tools inspection found only the legacy torch header and a STOP opcode.
- Safe tensor-only loading passed with `torch.load(..., weights_only=True)`.
- Every loaded value was an `OrderedDict` containing tensors.
- PNet includes two-class face classification and four-value box outputs.
- RNet includes face classification and box regression tensors.
- ONet additionally includes ten-value facial landmark outputs.
- License: MIT, copyright 2019 Timothy Esler.

These networks detect faces; they are not identity-recognition checkpoints. No InceptionResnet VGGFace2/CASIA-WebFace embedding checkpoint is present. The repository README says those much larger embedding checkpoints would normally be downloaded separately. They are not in the supplied tree. No MTCNN inference was run because the current verified YuNet/SFace pipeline does not need it.

### 8. Weapon detection repository

Files under `models/Weapon-Detection-using-Artificial-Intelligence-main/knife_detection/`:

| File | Bytes | SHA-256 |
|---|---:|---|
| `frozen_inference_graph.pb` | 23,017,607 | `12a2c71dc30b3a1174885dbffa21ed86128f8af42297d18b2e6ad0f2164d81c0` |
| `saved_model/saved_model.pb` | 23,105,955 | `0287032142fe3580afc071167d03a7811e79b41075632ffde9e6f63fe461fc5c` |
| `model.ckpt.data-00000-of-00001` | 22,466,740 | `7a5ba0a045e9e1e697e7e15726f15af65bf1651a480df7632b8b8373f797a51a` |
| `model.ckpt.index` | 8,882 | `813ed48188ebf8fa6f6a45818275e1e119ff37367d3665497b9828ab7fe65de4` |
| `model.ckpt.meta` | 1,140,940 | `a4f15bb3aa87000be28970a0886c06099fa01b6794fb54870578c12eddf9b04c` |
| `pipeline.config` | 4,083 | `6d1bf773e36938d383df66ffb23be938775f4c1fa93de69fec63cf8db4c2b860` |
| `checkpoint` | 77 | `dd1b025d2e155283f5e300ce95bf6d5b6bc0f7fe010db73daa6975eb896ab9cb` |

Verified configuration:

- SSD MobileNet v1.
- `num_classes: 6`.
- Fixed input resizer: 300 x 300.
- TensorFlow Object Detection post-processing.
- Expected graph names found: `image_tensor`, `detection_boxes`, `detection_scores`, `detection_classes`, `num_detections`.

Vendor README lists these classes in order:

1. Sniper rifle
2. Automatic Rifle
3. Submachine gun
4. Shotgun
5. Handgun
6. Knife

This list is not sufficient for integration. The required `data/gun.pbtxt` label map is absent. `gun_image_test.py` references that file, and `pipeline.config` references it externally. No embedded weapon-label strings were found in the graph. Therefore class-to-ID mapping cannot be independently verified from the supplied artifacts.

Additional blockers:

- The SavedModel directory contains only `saved_model.pb`; its `variables/` files are absent, so that SavedModel copy is incomplete.
- No model/dataset license file is present in the weapon repository.
- Vendor README specifies TensorFlow 1.14.0 and Python 3.7.3 and explicitly says TensorFlow 2.0+ is unsupported.
- Project Python is 3.11.9 and TensorFlow is not installed.
- No load or inference test was performed.

Decision: keep weapon inference disabled. Even after a compatible runtime is available, missing label-map provenance, dataset/license evidence, and held-out evaluation must be resolved before activation. Any future AI weapon output must remain an **unverified alert** requiring administrator review; it must not be presented as a confirmed fact.

## Catalog and manifest review

`models/pretrained_catalog.json` is schema version 1. It records source URLs, expected sizes, checksums, licenses where known, preprocessing contracts, and disabled status for unapproved models. It is **not** the runtime approval manifest required by `app/ai/model_artifacts.py`.

`models/model_manifest.json` is absent. Optional ONNX models therefore cannot be activated through the guarded runtime policy.

Catalog findings:

- YuNet and SFace local hashes match their catalog records.
- Intel person IR is disabled; referenced files are absent.
- Community mask ONNX candidate is disabled; referenced `mask_detector.onnx` is absent.
- Weapon entry has no approved artifact or verified classes.

## Safety and data conclusions

- YuNet and SFace contain model weights only; they do not contain enrolled identities.
- The existing gallery, once populated, contains biometric templates and must remain administrator-only.
- MTCNN files are face detectors, not a substitute for SFace identity embeddings.
- A mask H5 folder name or weapon repository name is not accepted as evidence of production readiness.
- Unknown people must not be automatically registered or assigned a guessed name.
- No accuracy, precision, recall, FPS improvement, or live-camera success is claimed by this static audit.
- No mask/weapon inference result was fabricated.

## Required work before further activation

1. Preserve the verified YuNet/SFace and HOG paths.
2. Add administrator-managed MySQL face profiles and consented samples; expose no raw embeddings or sample images publicly.
3. For mask: use an isolated compatible legacy runtime or a validated complete conversion, verify class order/preprocessing/outputs, establish dataset licensing, evaluate representative images, export/pin ONNX, then require an administrator-approved manifest.
4. For weapons: obtain the exact label map and model/dataset license provenance, validate artifact integrity and a supported runtime, evaluate false positives/negatives by class, pin an approved artifact, and retain unverified-alert review semantics.
5. Re-run load, inference, and live-camera tests after each actual integration and record only observed results.

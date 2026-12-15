# MASK AND WEAPON MODEL DEBUG REPORT

- Date: 2026-11-25
- Scope: existing local artifacts, source documentation, preprocessing contracts, runtime compatibility, provenance, application integration, and status reporting.
- Result: neither existing mask nor weapon artifact can be safely activated in the current Windows/Python application runtime. Both remain preserved and unavailable. No replacement model was downloaded, no model file was modified or deleted, and no accuracy is claimed.

## Executive decision

| Service | Existing artifact | Verified type | Current runtime result | Production state |
|---|---|---|---|---|
| Mask | `models/Face-Mask-Detection-master/densenet121_detection_model.h5` | Legacy Keras 2.3.0-TensorFlow HDF5, DenseNet121-style binary classifier | Missing TensorFlow; alternate Torch backend blocked by Windows Application Control | UNAVAILABLE |
| Weapon | `models/Weapon-Detection-using-Artificial-Intelligence-main/knife_detection/frozen_inference_graph.pb` | TensorFlow 1.x SSD MobileNet GraphDef | Missing TensorFlow; loader/output/label contract incompatible with current ONNX path | UNAVAILABLE |

The API and dashboard report the actual gate:

```text
unavailable: verified model manifest not configured
```

They do not show a green loaded state, fake inference time, invented classes, or a fake confidence.

## Audit environment

The read-only audit used the project environment:

- Windows 10 build 10.0.26300
- Python 3.11.9
- OpenCV 4.11.0.86
- NumPy 2.1.1
- PyTorch 2.15.0
- Keras 3.13.2
- h5py 3.11.0
- TensorFlow: not installed
- ONNX Runtime: not installed

Full measurements and hashes are in [docs/mask_weapon_runtime_audit_2026-11-25.json](mask_weapon_runtime_audit_2026-11-25.json). The audit did not persist AI evidence or events.

## Mask artifact inspection

### Artifact identity

- Path: `models/Face-Mask-Detection-master/densenet121_detection_model.h5`
- Size: 29,324,784 bytes
- SHA-256: `aef39c9938e7002b1ef9ddc0662549f8cb94a156cda64193e0eb39c17c28b8c9`
- HDF5 backend attribute: `tensorflow`
- Recorded Keras version: `2.3.0-tf`
- Layer count: 430
- Dataset count: 611
- Dataset payload bytes: 28,174,624
- HDF5 structural read: passed
- Dynamic Lambda/PyFunc/TFOpLambda layers: none found
- Final classifier: two-unit Dense layer with softmax

The README, license, and notebook were also hashed. The README's advertised accuracy was not treated as independently verified GUARDIAN-X accuracy.

### Preprocessing and class contract

The notebook establishes:

- Input shape: `[1, 224, 224, 3]` (NHWC).
- Normalization: divide pixel values by 255.
- Class order: `['no-mask', 'mask']`.
- Output index 0: without mask.
- Output index 1: with mask.
- Recorded notebook test accuracy: `0.6145833333333334`.
- Independently verified accuracy: false.

The notebook's evaluation code has material defects: one `test.resize(...)` return value is not assigned, and test normalization is inconsistent with the training path. Consequently, the recorded notebook score is not a reliable held-out evaluation of a converted production model.

### Load attempts and real limitations

Default Keras load failed with:

```text
ModuleNotFoundError: No module named 'tensorflow'
```

A Keras Torch-backend probe failed while importing a native dependency:

```text
ImportError: DLL load failed while importing _ml_dtypes_ext:
An Application Control policy has blocked this file.
```

No Application Control policy bypass was attempted. Historical loader errors also included legacy slash-containing layer names and missing nested objects:

```text
TypeError: Argument `name` must be a string and cannot contain character `/'.
Received: name=conv1/conv
```

```text
KeyError: Unable to synchronously open object (object 'conv' doesn't exist)
```

Installing or bypassing dependencies blindly would not establish a correct preprocessing contract, held-out accuracy, license compatibility, or safe deployment. Therefore the H5 file remains untouched and inactive.

## Weapon artifact inspection

### Artifact identity

Primary frozen graph:

- Path: `models/Weapon-Detection-using-Artificial-Intelligence-main/knife_detection/frozen_inference_graph.pb`
- Size: 23,017,607 bytes
- SHA-256: `12a2c71dc30b3a1174885dbffa21ed86128f8af42297d18b2e6ad0f2164d81c0`

Other inspected files include `saved_model/saved_model.pb`, checkpoint data/index/meta files, `pipeline.config`, and the checkpoint state file. Their sizes and SHA-256 values are preserved in the JSON audit.

Observed properties:

- Tensor names for `image_tensor`, `detection_boxes`, `detection_scores`, `detection_classes`, and `num_detections` are present.
- The SavedModel has no variable files and is incomplete.
- No `.pbtxt` label map is present.
- No license grant was found.
- TensorFlow is unavailable.

### Architecture and classes

`pipeline.config` identifies an SSD MobileNet v1 detector with six classes:

1. Sniper rifle
2. Automatic rifle
3. Submachine gun
4. Shotgun
5. Handgun
6. Knife

Its fixed resize is 300×300 and it uses TensorFlow Object Detection postprocessing. The project's verified ONNX detector supports YOLO/raw or end-to-end NMS layouts with fixed 640 letterboxing, RGB input, and `/255` normalization. It cannot truthfully decode this SSD graph's boxes/classes/postprocessing without a separately validated adapter and conversion.

The source documentation specifies Python 3.7.3 and TensorFlow 1.14.0 and explicitly does not support TensorFlow 2.0+. That environment does not match the current application runtime. Missing label-map and license provenance are additional blockers independent of runtime compatibility.

## Integration defects found and fixed

The unavailable status itself was initially vulnerable to false success reporting and incorrect classifier behavior if an artifact were approved later.

### Classifier tensor layout

[app/ai/model_artifacts.py](../app/ai/model_artifacts.py) now validates channel placement against the declared layout:

- NHWC: `shape[3] == 3`.
- NCHW: `shape[1] == 3`.

[app/ai/mask_detection_service.py](../app/ai/mask_detection_service.py) now constructs the batch accordingly instead of assuming NHWC.

### Output activation

The manifest schema requires an explicit output contract:

```json
"output_activation": "softmax"
```

or `"none"` for logits. The mask service applies softmax only for logits and does not apply it twice to probabilities. The example manifest was updated but remains unapproved.

### Failed inference no longer stays green

[app/ai/ai_manager.py](../app/ai/ai_manager.py), the mask service, and the weapon service now retain and expose runtime failures. A failed inference cannot leave a model reporting a stale ready state.

### Unavailable services are not measured as if executed

A blank real NumPy frame was analyzed through the production pipeline. The result was:

```json
{
  "services_run": ["face", "person"],
  "services_skipped": ["mask", "weapon"],
  "inference_ms": {
    "person": 0.0,
    "face": 12.0
  },
  "errors": []
}
```

Mask and weapon were not included in `services_run` and were not assigned fabricated timing values.

### Diagnostics do not mutate live state

Administrator diagnostic inference uses `analyze_with_metadata(..., record_state=False)`, so checking an uploaded image does not replace the live camera's current detection state.

### Truthful UI and caching

Mask/weapon status comes from the nested `/api/ai/models` response. The dashboard renders non-ready models as warning badges. Failed status fetches clear stale green indicators. Model and status responses use `Cache-Control: no-store`.

The browser confirmed warning badges for both services and green badges only for ready face/person services while the camera and worker were fresh.

## Weapon alert safety

[app/ai/weapon_detection_service.py](../app/ai/weapon_detection_service.py) preserves the required semantics for every prediction:

- Prefix: `UNVERIFIED AI ALERT: possible <class>`.
- Severity: `critical`.
- Verification status: `unverified`.

A model prediction must be confirmed or dismissed by an administrator. It is never described as confirmed proof that a weapon exists. Threat state blocks/cancels access and never authorizes it.

Because no approved weapon artifact is loaded, no live weapon prediction or weapon accuracy result was produced. Tests verify the safety contract without claiming real detector inference.

## Approval gate

[app/ai/model_artifacts.py](../app/ai/model_artifacts.py) requires, at minimum:

- Schema version 2.
- Explicit administrator approval.
- A contained relative artifact path.
- Exact byte size and SHA-256.
- HTTPS provenance.
- License information.
- Non-pickle ONNX format.
- Valid input/output tensor contracts.
- Explicit classifier layout and output activation when applicable.

`models/model_manifest.json` is absent. [models/model_manifest.example.json](../models/model_manifest.example.json) is a placeholder and does not approve either artifact. `.env` references `.pt` files that do not exist, but the production model code does not use those values.

## Required path to activation

These are future acceptance conditions, not work silently performed during debugging:

1. Establish model and dataset provenance and license compatibility.
2. Preserve the original artifacts and convert only in a validated isolated environment.
3. Validate the exact input layout, resize, color order, normalization, output activation, box decoding, class-index map, and score semantics.
4. Evaluate on a labeled held-out set and report confusion matrices, false positives, false negatives, thresholds, and hardware/lighting limitations.
5. For the weapon detector, independently validate administrator review and threat gating behavior.
6. Produce a non-pickle ONNX artifact and record its exact size/hash in an administrator-approved manifest.
7. Run real CPU inference and regression tests before enabling the service.

Until then, unavailable is the only truthful state.

## Automated verification and untested hardware

The final complete project suite passed:

```text
191 passed, 6 warnings, 28 subtests passed in 17.28s
```

Coverage includes artifact approval validation, NHWC/NCHW handling, logit/softmax handling, unavailable-service skipping, runtime failure status, diagnostic isolation, unverified weapon alert semantics, and dashboard/model API truthfulness.

NOT TESTED:

- Real mask classification on a held-out image set.
- Real weapon detection on a controlled image/video set.
- Converted ONNX inference, because no validated conversion was approved.
- Cross-platform or alternate TensorFlow runtime deployment.
- Physical Mega, R307, keypad, LCD, PIR, reed, relay, solenoid, RGB, and buzzer behavior.

No replacement weights were downloaded. No existing model file was modified or deleted.

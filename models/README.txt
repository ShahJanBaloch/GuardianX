Verified pretrained ONNX models belong in this directory, separate from Python
application source. YuNet and SFace are pinned in pretrained_catalog.json and
can be installed with scripts/download_face_models.py.

Optional mask and weapon models must be documented, administrator-approved ONNX
artifacts registered with scripts/register_model.py. Approved weights are copied
to models/approved/<kind>_detection_<hash>.onnx and referenced by the schema-v2
models/model_manifest.json. Registration is unapproved by default; activation
requires --approve after reviewing the publisher model card, dataset, labels and
license. Exact size and SHA-256 are checked before loading.

Do not place arbitrary .pt/pickle weights here. The runtime rejects them.
Standard COCO YOLO weights are not weapon detectors. Intel person-detection
retail-0013 remains disabled because publisher checksums disagree with the XML
bytes served by Intel; OpenCV HOG is the active fallback. See
docs/ai_model_report.md for the complete decision record and test procedure.

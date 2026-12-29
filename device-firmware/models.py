"""
models.py — load and run lightweight models on the Pi (inference only)
======================================================================

No training code lives here — train/export on your main machine (train_face.py /
model-export.py) and load the result here.

Supported:
  Face recognition (home owner only) -> OpenCV LBPH recognizer (.yml + .json)
      Requires OpenCV contrib build (cv2.face). On Raspberry Pi OS Debian,
      python3-opencv already includes cv2.face (uninstall pip opencv-python
      inside a venv if it shadows the system build).

  Person detection -> Pure NCNN YOLOv8n (NO PyTorch / Ultralytics needed!)
      Loads yolov8n_ncnn_model/ (model.ncnn.param + model.ncnn.bin, 320x320).
      Uses ~40 MB RAM and 2 CPU threads — safe on a Pi 4B (2 GB).
      Falls back to Ultralytics YOLO if given a .pt weights path.

  Face detection -> built-in Haar cascade (cached in memory).
"""

import json
from pathlib import Path

import cv2
import numpy as np

from config import MODELS

_FACE_CASCADE = None
_CLAHE = None


def _get_clahe():
    global _CLAHE
    if _CLAHE is None:
        _CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return _CLAHE


def normalize_gray_clahe(gray):
    """Apply CLAHE + light Gaussian blur to stabilize visible vs IR LED lighting."""
    eq = _get_clahe().apply(gray)
    return cv2.GaussianBlur(eq, (3, 3), 0)


def preprocess_for_yolo(bgr):
    """Normalize nighttime IR monochrome / magenta-cast OV5647 frames for YOLOv8n.

    Daytime RGB frames pass through untouched. Under IR LEDs or heavy purple/pink
    IR-cut cast, neutralizes color distortion and applies CLAHE so COCO person
    detection stays accurate in dark rooms.
    """
    if bgr is None or bgr.ndim != 3:
        return bgr
    small = cv2.resize(bgr, (64, 48), interpolation=cv2.INTER_AREA)
    b_mean, g_mean, r_mean = [float(v) for v in cv2.mean(small)[:3]]
    luma = 0.114 * b_mean + 0.587 * g_mean + 0.299 * r_mean
    magenta_cast = ((r_mean + b_mean) * 0.5 - g_mean) > 18.0
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    low_sat = float(np.mean(hsv[:, :, 1])) < 28.0

    if luma < 75.0 or magenta_cast or low_sat:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        norm = normalize_gray_clahe(gray)
        return cv2.cvtColor(norm, cv2.COLOR_GRAY2BGR)
    return bgr


def _find_haar_cascade():
    """Locate haarcascade_frontalface_default.xml across Debian & pip OpenCV."""
    here = Path(__file__).resolve().parent
    candidates = [
        here / "models" / "haarcascade_frontalface_default.xml",
        here / "haarcascade_frontalface_default.xml",
    ]
    if hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
        candidates.append(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
    candidates.extend([
        Path("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml"),
        Path("/usr/share/opencv/haarcascades/haarcascade_frontalface_default.xml"),
    ])
    for p in candidates:
        if p.exists():
            return str(p)
    raise FileNotFoundError(
        "haarcascade_frontalface_default.xml not found. "
        "On Raspberry Pi OS, run: sudo apt install -y opencv-data"
    )


def _get_face_cascade():
    global _FACE_CASCADE
    if _FACE_CASCADE is None:
        xml_path = _find_haar_cascade()
        cascade = cv2.CascadeClassifier(xml_path)
        if cascade.empty():
            raise RuntimeError("Failed to load Haar cascade: %s" % xml_path)
        _FACE_CASCADE = cascade
    return _FACE_CASCADE


# ---------------------------------------------------------------------------
# Face detection (built-in, no download)
# ---------------------------------------------------------------------------
def detect_faces(image, scale_factor=1.1, min_neighbors=7, min_size=(65, 65)):
    """Return a list of (x, y, w, h) face boxes in a BGR image, filtering out flat walls."""
    raw_gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    eq = normalize_gray_clahe(raw_gray)
    candidates = _get_face_cascade().detectMultiScale(
        eq, scale_factor, min_neighbors, minSize=min_size
    )
    filtered = []
    for (x, y, w, h) in candidates:
        ratio = float(w) / max(1.0, float(h))
        if not (0.7 <= ratio <= 1.4):
            continue
        crop = raw_gray[y:y + h, x:x + w]
        if crop.size == 0 or float(np.std(crop)) < 14.0:
            continue
        filtered.append((int(x), int(y), int(w), int(h)))
    return filtered


def largest_face(image, **kwargs):
    """Return the largest (x, y, w, h) face box, or None."""
    faces = detect_faces(image, **kwargs)
    if len(faces) == 0:
        return None
    return max(faces, key=lambda f: f[2] * f[3])


def load_labels_file(labels_path):
    """Load {int_label: name} from a JSON file (supports string or int keys)."""
    p = Path(labels_path)
    if not p.exists():
        return {}
    raw = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for k, v in raw.items():
        try:
            out[int(k)] = str(v)
        except (TypeError, ValueError):
            continue
    return out


# ---------------------------------------------------------------------------
# Face recognition (OpenCV LBPH, home owner only)
# ---------------------------------------------------------------------------
class FaceRecognizer:
    """Load a trained OpenCV LBPH face recognizer and run it on face crops."""

    def __init__(self, model_path=None, labels=None, threshold=None, size=None):
        self.recognizer = None
        self.labels = {}
        self.threshold = MODELS.get("face_threshold", 60.0) if threshold is None else float(threshold)
        self.size = MODELS.get("face_size", 200) if size is None else int(size)
        if isinstance(labels, (str, Path)):
            self.labels = load_labels_file(labels)
        elif labels:
            self.labels = {int(k): str(v) for k, v in labels.items()}
        if model_path:
            self.load(model_path)

    def load(self, model_path, labels_path=None):
        if not hasattr(cv2, "face") or not hasattr(cv2.face, "LBPHFaceRecognizer_create"):
            raise RuntimeError(
                "cv2.face (LBPH) not available in this OpenCV build (%s). "
                "Install python3-opencv (or opencv-contrib-python) and uninstall plain opencv-python."
                % cv2.__version__
            )
        rec = cv2.face.LBPHFaceRecognizer_create()
        rec.read(str(model_path))
        self.recognizer = rec
        if labels_path is not None:
            self.labels = load_labels_file(labels_path)
        return self

    def preprocess(self, face_img):
        raw_gray = cv2.cvtColor(face_img, cv2.COLOR_BGR2GRAY) if face_img.ndim == 3 else face_img
        raw_std = float(np.std(raw_gray)) if raw_gray.size else 0.0
        if self.size and (raw_gray.shape[0] != self.size or raw_gray.shape[1] != self.size):
            gray = cv2.resize(raw_gray, (self.size, self.size), interpolation=cv2.INTER_AREA)
        else:
            gray = raw_gray
        return normalize_gray_clahe(gray), raw_std

    @staticmethod
    def sharpness(face_img, size: int = 200) -> float:
        """Laplacian variance of resized grayscale crop (low = motion blur)."""
        if face_img is None or face_img.size == 0:
            return 0.0
        gray = cv2.cvtColor(face_img, cv2.COLOR_BGR2GRAY) if face_img.ndim == 3 else face_img
        if size and (gray.shape[0] != size or gray.shape[1] != size):
            gray = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    def recognize(self, face_img):
        """Return (label_id, distance, name, is_match). LOWER distance = better match."""
        if self.recognizer is None:
            raise RuntimeError("No recognizer loaded. Call load(path) first.")
        gray, raw_std = self.preprocess(face_img)
        if raw_std < 14.0:
            return -1, 999.0, "rejected", False
        label, distance = self.recognizer.predict(gray)
        name = self.labels.get(label, "id_%d" % label)
        is_match = float(distance) <= self.threshold
        return int(label), float(distance), (name if is_match else "unknown"), is_match

    def recognize_faces(self, frame):
        """Return list of dict results for all detected faces in a BGR frame."""
        results = []
        for (x, y, w, h) in detect_faces(frame):
            crop = frame[y:y + h, x:x + w]
            label, dist, name, is_match = self.recognize(crop)
            results.append({
                "box": (int(x), int(y), int(w), int(h)),
                "label": label,
                "distance": round(dist, 1),
                "name": name,
                "match": is_match,
                "sharpness": round(self.sharpness(crop, self.size), 1),
            })
        return results

    def recognize_person_faces(self, frame, person_boxes):
        """Run face detection/LBPH ONLY inside the upper region of YOLO person boxes.

        Prevents flat walls, door frames, or background textures from being
        classified as a registered face.
        """
        if not person_boxes:
            return []
        h_img, w_img = frame.shape[:2]
        results = []
        for det in person_boxes:
            x1, y1, x2, y2 = int(det[0]), int(det[1]), int(det[2]), int(det[3])
            bw = max(1, x2 - x1)
            bh = max(1, y2 - y1)
            rx1 = max(0, x1 - int(bw * 0.1))
            rx2 = min(w_img, x2 + int(bw * 0.1))
            ry1 = max(0, y1 - int(bh * 0.1))
            ry2 = min(h_img, y1 + int(bh * 0.7))
            if rx2 - rx1 < 48 or ry2 - ry1 < 48:
                continue
            roi = frame[ry1:ry2, rx1:rx2]
            for (fx, fy, fw, fh) in detect_faces(roi, min_neighbors=5, min_size=(48, 48)):
                crop = roi[fy:fy + fh, fx:fx + fw]
                label, dist, name, is_match = self.recognize(crop)
                results.append({
                    "box": (rx1 + int(fx), ry1 + int(fy), int(fw), int(fh)),
                    "label": label,
                    "distance": round(dist, 1),
                    "name": name,
                    "match": is_match,
                    "sharpness": round(self.sharpness(crop, self.size), 1),
                })
        return results

    def recognize_largest_face(self, frame, person_boxes=None):
        """Recognize the largest face (optionally gated to YOLO person boxes)."""
        if person_boxes is not None:
            results = self.recognize_person_faces(frame, person_boxes)
            if not results:
                return None
            best = max(results, key=lambda r: r["box"][2] * r["box"][3])
            return best["box"], best["label"], best["distance"], best["name"], best["match"]
        box = largest_face(frame)
        if box is None:
            return None
        x, y, w, h = box
        label, dist, name, is_match = self.recognize(frame[y:y + h, x:x + w])
        return (int(x), int(y), int(w), int(h)), label, dist, name, is_match

    @staticmethod
    def annotate(image, results):
        out = image.copy()
        for r in results:
            x, y, w, h = r["box"]
            color = (0, 220, 0) if r["match"] else (0, 80, 255)
            text = "%s (%.0f)" % (r["name"], r["distance"])
            cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
            cv2.putText(out, text, (x, max(18, y - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        return out


# ---------------------------------------------------------------------------
# Person detection — pure NCNN YOLOv8n (no PyTorch overhead)
# ---------------------------------------------------------------------------
def _letterbox(bgr, new_shape=320, color=(114, 114, 114)):
    """Resize with aspect ratio preserved and pad to square."""
    h, w = bgr.shape[:2]
    scale = min(new_shape / float(w), new_shape / float(h))
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    pad_w = (new_shape - nw) / 2.0
    pad_h = (new_shape - nh) / 2.0
    top, bottom = int(round(pad_h - 0.1)), int(round(pad_h + 0.1))
    left, right = int(round(pad_w - 0.1)), int(round(pad_w + 0.1))
    padded = cv2.copyMakeBorder(
        resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color
    )
    return padded, scale, left, top


def resolve_ncnn_model_dir(model_path=None):
    """Locate a YOLOv8 NCNN model directory containing param/bin files."""
    candidates = []
    if model_path:
        candidates.append(Path(model_path))
    here = Path(__file__).resolve().parent
    candidates.extend([
        here / MODELS.get("person_detector", "models/yolov8n_ncnn_model"),
        here / "models" / "yolov8n_ncnn_model",
        here / "yolov8n_ncnn_model",
        here.parent / "yolov8n_ncnn_model",
    ])
    for c in candidates:
        if c.is_dir() and (c / "model.ncnn.param").exists() and (c / "model.ncnn.bin").exists():
            return c
    return None


class NCNNPersonDetector:
    """Lightweight YOLOv8n person detector using pure ncnn (no PyTorch)."""

    backend = "ncnn"

    def __init__(self, model_dir=None, class_ids=(0,), conf=None, iou=None,
                 imgsz=320, num_threads=None):
        import ncnn
        self._ncnn = ncnn

        resolved = resolve_ncnn_model_dir(model_dir)
        if resolved is None:
            raise FileNotFoundError(
                "NCNN model folder not found (expected model.ncnn.param & model.ncnn.bin in %s)"
                % (model_dir or MODELS.get("person_detector"))
            )
        self.model_path = str(resolved)
        self.imgsz = int(imgsz)
        self.class_ids = tuple(class_ids)
        self.conf = float(MODELS.get("person_conf", 0.40) if conf is None else conf)
        self.iou = float(MODELS.get("person_iou", 0.45) if iou is None else iou)
        self.num_threads = int(MODELS.get("person_threads", 2) if num_threads is None else num_threads)

        # Read imgsz from metadata.yaml if present
        meta = resolved / "metadata.yaml"
        if meta.exists():
            text = meta.read_text(encoding="utf-8", errors="ignore")
            if "imgsz:" in text:
                for line in text.splitlines():
                    line = line.strip()
                    if line.startswith("- ") and line[2:].isdigit():
                        self.imgsz = int(line[2:])
                        break

        net = ncnn.Net()
        net.opt.num_threads = self.num_threads
        net.opt.use_vulkan_compute = False
        net.opt.use_fp16_storage = False
        if net.load_param(str(resolved / "model.ncnn.param")) != 0:
            raise RuntimeError("Failed to load NCNN param: %s" % (resolved / "model.ncnn.param"))
        if net.load_model(str(resolved / "model.ncnn.bin")) != 0:
            raise RuntimeError("Failed to load NCNN bin: %s" % (resolved / "model.ncnn.bin"))
        self.net = net

    def detect(self, image):
        """Return list of (x1, y1, x2, y2, conf, class_id) in original image coords."""
        proc = preprocess_for_yolo(image)
        h_orig, w_orig = proc.shape[:2]
        padded, scale, pad_l, pad_t = _letterbox(proc, self.imgsz)
        # Convert BGR -> RGB and create normalized CHW ncnn.Mat
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        in_mat = self._ncnn.Mat.from_pixels(
            rgb, self._ncnn.Mat.PixelType.PIXEL_RGB, self.imgsz, self.imgsz
        )
        in_mat.substract_mean_normalize([0.0, 0.0, 0.0], [1.0 / 255.0] * 3)

        with self.net.create_extractor() as ex:
            ex.input("in0", in_mat)
            ret, out_mat = ex.extract("out0")
        if ret != 0:
            raise RuntimeError("NCNN inference failed (code %d)" % ret)

        arr = np.array(out_mat)
        # Expected YOLOv8 output: [4 + num_classes, num_anchors]
        if arr.ndim == 3:
            arr = arr[0]
        if arr.shape[0] > arr.shape[1] and arr.shape[1] <= 128:
            arr = arr.T
        if arr.shape[0] < 5:
            return []

        boxes_xywh = arr[:4, :].T   # (N, 4) -> cx, cy, w, h in imgsz coords
        class_scores = arr[4:, :]   # (C, N)

        sel_scores = class_scores[list(self.class_ids), :]  # (K, N)
        best_k = np.argmax(sel_scores, axis=0)
        best_conf = sel_scores[best_k, np.arange(sel_scores.shape[1])]

        keep = best_conf >= self.conf
        if not np.any(keep):
            return []

        boxes_xywh = boxes_xywh[keep]
        best_conf = best_conf[keep]
        best_cls = np.array(self.class_ids)[best_k[keep]]

        # Convert cx, cy, w, h -> x, y, w, h in original frame coordinates
        cx = (boxes_xywh[:, 0] - pad_l) / scale
        cy = (boxes_xywh[:, 1] - pad_t) / scale
        bw = boxes_xywh[:, 2] / scale
        bh = boxes_xywh[:, 3] / scale
        x1 = np.clip(cx - bw / 2.0, 0, w_orig - 1)
        y1 = np.clip(cy - bh / 2.0, 0, h_orig - 1)
        x2 = np.clip(cx + bw / 2.0, 0, w_orig - 1)
        y2 = np.clip(cy + bh / 2.0, 0, h_orig - 1)

        nms_boxes = np.stack([x1, y1, x2 - x1, y2 - y1], axis=1).tolist()
        confs = best_conf.astype(float).tolist()
        idxs = cv2.dnn.NMSBoxes(nms_boxes, confs, self.conf, self.iou)
        if len(idxs) == 0:
            return []

        detections = []
        for i in np.array(idxs).reshape(-1):
            detections.append((
                int(x1[i]), int(y1[i]), int(x2[i]), int(y2[i]),
                float(best_conf[i]), int(best_cls[i]),
            ))
        return detections

    def person_present(self, image):
        return len(self.detect(image)) > 0

    @staticmethod
    def annotate(image, detections):
        out = image.copy()
        for det in detections:
            x1, y1, x2, y2, conf = det[0], det[1], det[2], det[3], det[4]
            cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(out, "person %.2f" % conf, (x1, max(18, y1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 2)
        return out

    def close(self):
        self.net = None


# ---------------------------------------------------------------------------
# PersonDetector wrapper (uses NCNN automatically when available)
# ---------------------------------------------------------------------------
class PersonDetector:
    """Detect people using NCNN YOLOv8n (preferred) or Ultralytics YOLO (.pt)."""

    def __init__(self, model_path=None, class_ids=(0,), conf=None):
        model_path = model_path or MODELS["person_detector"]
        conf = MODELS.get("person_conf", 0.40) if conf is None else conf
        ncnn_dir = resolve_ncnn_model_dir(model_path) if not str(model_path).endswith(".pt") else None
        if ncnn_dir is not None:
            self._impl = NCNNPersonDetector(ncnn_dir, class_ids=class_ids, conf=conf)
            self.backend = "ncnn"
        else:
            from ultralytics import YOLO
            self._yolo = YOLO(str(model_path))
            self._impl = None
            self.backend = "ultralytics"
        self.model_path = str(ncnn_dir or model_path)
        self.class_ids = list(class_ids)
        self.conf = conf

    def detect(self, image):
        if self._impl is not None:
            return self._impl.detect(image)
        results = self._yolo.predict(image, classes=self.class_ids,
                                     conf=self.conf, verbose=False)
        if not results or results[0].boxes is None:
            return []
        dets = []
        for box in results[0].boxes:
            x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
            conf = float(box.conf[0])
            cls = int(box.cls[0])
            dets.append((x1, y1, x2, y2, conf, cls))
        return dets

    def person_present(self, image):
        return len(self.detect(image)) > 0

    def annotate(self, image, boxes=None):
        dets = boxes if boxes is not None else self.detect(image)
        return NCNNPersonDetector.annotate(image, dets)


# ---------------------------------------------------------------------------
# Neural face recognition — OpenCV YuNet + SFace (128-D cosine embeddings)
# ---------------------------------------------------------------------------
def resolve_sface_models():
    """Return (yunet_path, sface_path) if both OpenCV Zoo ONNX models exist, else None."""
    here = Path(__file__).resolve().parent
    yn_cfg = Path(MODELS.get("face_yunet", "models/face_detection_yunet_2023mar.onnx"))
    sf_cfg = Path(MODELS.get("face_sface", "models/face_recognition_sface_2021dec.onnx"))
    yn = yn_cfg if yn_cfg.is_absolute() else (here / yn_cfg)
    sf = sf_cfg if sf_cfg.is_absolute() else (here / sf_cfg)
    if not yn.exists() and yn_cfg.exists():
        yn = yn_cfg
    if not sf.exists() and sf_cfg.exists():
        sf = sf_cfg
    if yn.exists() and sf.exists() and hasattr(cv2, "FaceDetectorYN") and hasattr(cv2, "FaceRecognizerSF"):
        return yn, sf
    return None


_yunet_detectors: dict[tuple[str, float], object] = {}


def detect_faces_yunet(image, yunet_path=None, score_threshold: float = 0.72):
    """Detect faces with YuNet and return [(x, y, w, h), ...] sorted largest first."""
    if image is None or image.size == 0:
        return []
    pair = resolve_sface_models()
    yn = Path(yunet_path) if yunet_path else (pair[0] if pair else None)
    if yn is None or not yn.exists() or not hasattr(cv2, "FaceDetectorYN"):
        return detect_faces(image)
    h, w = image.shape[:2]
    if h < 48 or w < 48:
        return []
    key = (str(yn), float(score_threshold))
    det = _yunet_detectors.get(key)
    if det is None:
        det = cv2.FaceDetectorYN.create(str(yn), "", (w, h), float(score_threshold), 0.3, 50)
        _yunet_detectors[key] = det
    det.setInputSize((w, h))
    _, faces = det.detect(image)
    if faces is None or len(faces) == 0:
        return []
    boxes = []
    for f in faces:
        x, y, fw, fh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
        x = max(0, x)
        y = max(0, y)
        fw = min(w - x, fw)
        fh = min(h - y, fh)
        if fw >= 36 and fh >= 36:
            boxes.append((x, y, fw, fh))
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    return boxes


class SFaceRecognizer:
    """128-D neural face recognizer using OpenCV YuNet + SFace ONNX models.

    Exposes the same interface as FaceRecognizer, mapping cosine similarity in
    [-1, 1] to distance = (1 - cosine) * 100 (lower = better match).
    """

    backend = "sface"

    def __init__(
        self,
        embeddings_path=None,
        labels_path=None,
        cosine_threshold=None,
        yunet_path=None,
        sface_path=None,
        score_threshold: float = 0.72,
    ):
        import threading

        pair = resolve_sface_models()
        if pair is None and not (yunet_path and sface_path):
            raise FileNotFoundError("YuNet/SFace ONNX models not found")
        self.yunet_path = str(yunet_path or pair[0])
        self.sface_path = str(sface_path or pair[1])
        self.cosine_threshold = float(
            MODELS.get("face_sface_cosine_threshold", 0.42)
            if cosine_threshold is None
            else cosine_threshold
        )
        # Convert cosine threshold -> distance threshold so firmware consensus math matches
        self.threshold = round((1.0 - self.cosine_threshold) * 100.0, 1)
        self.centroid_floor = max(0.32, self.cosine_threshold - 0.06)
        self.size = 112
        self.score_threshold = float(score_threshold)
        self._lock = threading.Lock()
        self.detector = cv2.FaceDetectorYN.create(
            self.yunet_path, "", (640, 480), self.score_threshold, 0.3, 50
        )
        self.recognizer = cv2.FaceRecognizerSF.create(self.sface_path, "")
        self.labels: dict[int, str] = {}
        self.centroids: dict[int, np.ndarray] = {}
        self.prototypes: dict[int, np.ndarray] = {}
        if embeddings_path is not None:
            self.load(embeddings_path, labels_path)

    def load(self, embeddings_path, labels_path=None):
        p = Path(embeddings_path)
        if not p.exists():
            raise FileNotFoundError(f"Face embeddings file not found: {p}")
        data = np.load(str(p), allow_pickle=False)
        self.centroids = {}
        self.prototypes = {}
        for key in data.files:
            if key.startswith("centroid_"):
                lid = int(key.split("_", 1)[1])
                vec = data[key].astype(np.float32).reshape(-1)
                norm = float(np.linalg.norm(vec))
                if norm > 1e-8:
                    self.centroids[lid] = vec / norm
            elif key.startswith("protos_"):
                lid = int(key.split("_", 1)[1])
                mat = data[key].astype(np.float32)
                if mat.ndim == 1:
                    mat = mat.reshape(1, -1)
                norms = np.linalg.norm(mat, axis=1, keepdims=True)
                self.prototypes[lid] = mat / np.maximum(norms, 1e-8)
        if not self.centroids:
            raise ValueError(f"No face centroids found in {p}")
        if labels_path is not None:
            self.labels = load_labels_file(labels_path)
        return self

    def match_embedding(self, feat: np.ndarray) -> tuple[int, float, str, bool, float]:
        """Match one L2-normalized 128-D embedding against all enrolled people.

        Returns (label_id, distance, name, is_match, best_score).
        """
        vec = feat.astype(np.float32).reshape(-1)
        norm = float(np.linalg.norm(vec))
        if norm <= 1e-8 or not self.centroids:
            return -1, 100.0, "unknown", False, 0.0
        vec = vec / norm

        best_lid = -1
        best_score = -1.0
        best_centroid_cos = -1.0
        for lid, centroid in self.centroids.items():
            cos_c = float(np.dot(vec, centroid))
            protos = self.prototypes.get(lid)
            if protos is not None and len(protos) > 0:
                sims = protos @ vec
                top_k = np.sort(sims)[-min(3, len(sims)):]
                top_mean = float(np.mean(top_k))
                score = 0.6 * cos_c + 0.4 * top_mean
            else:
                score = cos_c
            if score > best_score:
                best_score = score
                best_centroid_cos = cos_c
                best_lid = lid

        dist = max(0.0, (1.0 - best_score) * 100.0)
        is_match = (
            best_score >= self.cosine_threshold
            and best_centroid_cos >= self.centroid_floor
        )
        name = self.labels.get(best_lid, "id_%d" % best_lid) if is_match else "unknown"
        return int(best_lid), float(dist), name, bool(is_match), float(best_score)

    def _detect_and_match(self, roi, offset_x: int = 0, offset_y: int = 0):
        if roi is None or roi.size == 0:
            return []
        h, w = roi.shape[:2]
        if h < 48 or w < 48:
            return []
        with self._lock:
            self.detector.setInputSize((w, h))
            _, faces = self.detector.detect(roi)
            if faces is None or len(faces) == 0:
                return []
            results = []
            for f in faces:
                fx, fy, fw, fh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
                if fw < 36 or fh < 36:
                    continue
                aligned = self.recognizer.alignCrop(roi, f)
                raw_gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
                if float(np.std(raw_gray)) < 12.0:
                    continue
                feat = self.recognizer.feature(aligned)
                sharp = FaceRecognizer.sharpness(aligned, self.size)
                lid, dist, name, is_match, score = self.match_embedding(feat)
                results.append({
                    "box": (offset_x + max(0, fx), offset_y + max(0, fy), int(fw), int(fh)),
                    "label": lid,
                    "distance": round(dist, 1),
                    "cosine": round(score, 3),
                    "name": name,
                    "match": is_match,
                    "sharpness": round(sharp, 1),
                })
        return results

    def recognize_faces(self, frame):
        return self._detect_and_match(frame, 0, 0)

    def recognize_person_faces(self, frame, person_boxes):
        """Run YuNet + SFace ONLY inside the upper region of YOLO person boxes."""
        if not person_boxes:
            return []
        h_img, w_img = frame.shape[:2]
        results = []
        for det in person_boxes:
            x1, y1, x2, y2 = int(det[0]), int(det[1]), int(det[2]), int(det[3])
            bw = max(1, x2 - x1)
            bh = max(1, y2 - y1)
            rx1 = max(0, x1 - int(bw * 0.1))
            rx2 = min(w_img, x2 + int(bw * 0.1))
            ry1 = max(0, y1 - int(bh * 0.1))
            ry2 = min(h_img, y1 + int(bh * 0.7))
            if rx2 - rx1 < 48 or ry2 - ry1 < 48:
                continue
            results.extend(self._detect_and_match(frame[ry1:ry2, rx1:rx2], rx1, ry1))
        return results

    def recognize_largest_face(self, frame, person_boxes=None):
        results = (
            self.recognize_person_faces(frame, person_boxes)
            if person_boxes is not None
            else self.recognize_faces(frame)
        )
        if not results:
            return None
        best = max(results, key=lambda r: r["box"][2] * r["box"][3])
        return best["box"], best["label"], best["distance"], best["name"], best["match"]

    @staticmethod
    def annotate(image, results):
        return FaceRecognizer.annotate(image, results)


# ---------------------------------------------------------------------------
# Convenience builders (paths come from config.MODELS)
# ---------------------------------------------------------------------------
def load_face_recognizer(path=None, labels=None, threshold=None):
    """Load SFace neural recognizer when ONNX models + embeddings exist, else LBPH."""
    labels_path = labels if labels is not None else MODELS.get("face_labels")
    if path is None:
        here = Path(__file__).resolve().parent
        emb_cfg = Path(MODELS.get("face_embeddings", "models/face_embeddings.npz"))
        emb_path = emb_cfg if emb_cfg.is_absolute() else (here / emb_cfg)
        if not emb_path.exists() and emb_cfg.exists():
            emb_path = emb_cfg
        if resolve_sface_models() is not None and emb_path.exists():
            return SFaceRecognizer(
                embeddings_path=emb_path,
                labels_path=labels_path,
                cosine_threshold=threshold,
            )
    return FaceRecognizer(
        path or MODELS["face_recognizer"],
        labels_path,
        threshold=threshold,
    )


def load_person_detector(path=None, class_ids=(0,), conf=None):
    return PersonDetector(path or MODELS["person_detector"], class_ids, conf)


if __name__ == "__main__":
    print("models.py self-test:")
    print("  cv2:", cv2.__version__, "has cv2.face:", hasattr(cv2, "face"))
    print("  NCNN model dir:", resolve_ncnn_model_dir())
    try:
        from picamera2 import Picamera2
        picam2 = Picamera2()
        picam2.configure(picam2.create_preview_configuration(
            main={"size": (640, 480), "format": "RGB888"}))
        picam2.start()
        try:
            # Picamera2 format="RGB888" is already BGR byte order for OpenCV.
            bgr = picam2.capture_array()
        finally:
            picam2.stop()
            picam2.close()
        faces = detect_faces(bgr)
        print("  detected %d face(s) in one test frame." % len(faces))
    except Exception as e:
        print("  (camera/face self-test skipped: %s)" % e)

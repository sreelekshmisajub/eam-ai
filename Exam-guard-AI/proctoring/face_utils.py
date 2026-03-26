import base64

import cv2
import numpy as np

try:
    import face_recognition
    print("✅ High-performance Face Recognition model (dlib) loaded successfully")
except Exception:  # pragma: no cover - optional runtime dependency
    face_recognition = None
    print("⚠️ High-performance Face Recognition (dlib) not found. Using standard OpenCV fallback.")


FACE_CASCADE = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)
FACE_IMAGE_SIZE = 96
LBPH_AVAILABLE = hasattr(cv2, "face") and hasattr(cv2.face, "LBPHFaceRecognizer_create")


def _cosine_similarity(left, right):
    denominator = float(np.linalg.norm(left) * np.linalg.norm(right))
    if not denominator:
        return 0.0
    return float(np.dot(left, right) / denominator)


def _normalized_histogram(values, bins):
    histogram, _ = np.histogram(values, bins=bins, range=(0, bins))
    histogram = histogram.astype("float32")
    total = float(histogram.sum())
    if total:
        histogram /= total
    return histogram


def _lbp_histogram(face_region):
    center = face_region[1:-1, 1:-1]
    neighbors = [
        face_region[:-2, :-2],
        face_region[:-2, 1:-1],
        face_region[:-2, 2:],
        face_region[1:-1, 2:],
        face_region[2:, 2:],
        face_region[2:, 1:-1],
        face_region[2:, :-2],
        face_region[1:-1, :-2],
    ]
    lbp = np.zeros_like(center, dtype=np.uint8)
    for bit, neighbor in enumerate(neighbors):
        lbp |= ((neighbor >= center) << bit).astype(np.uint8)
    return _normalized_histogram(lbp.ravel(), 256)


def _prominent_faces(faces):
    if len(faces) <= 1:
        return list(faces)

    largest_area = max(rect[2] * rect[3] for rect in faces)
    minimum_prominent_area = largest_area * 0.12
    return [rect for rect in faces if rect[2] * rect[3] >= minimum_prominent_area]


def _normalized_face_region(gray, face_box):
    x, y, w, h = face_box
    margin_x = int(w * 0.18)
    margin_y = int(h * 0.18)
    x0 = max(x - margin_x, 0)
    y0 = max(y - margin_y, 0)
    x1 = min(x + w + margin_x, gray.shape[1])
    y1 = min(y + h + margin_y, gray.shape[0])

    face_region = gray[y0:y1, x0:x1]
    if face_region.size == 0:
        return None

    face_region = cv2.equalizeHist(face_region)
    face_region = cv2.GaussianBlur(face_region, (3, 3), 0)
    return cv2.resize(face_region, (128, 128))


def _signature_face_image(signature):
    face_image = np.asarray(signature.get("face_image", []), dtype=np.uint8)
    face_shape = signature.get("face_shape") or [FACE_IMAGE_SIZE, FACE_IMAGE_SIZE]

    if face_image.size == 0 or len(face_shape) != 2:
        return None

    expected_size = int(face_shape[0]) * int(face_shape[1])
    if face_image.size != expected_size:
        return None

    return face_image.reshape((int(face_shape[0]), int(face_shape[1])))


def decode_base64_image(data_uri):
    if not data_uri or "," not in data_uri:
        return None

    try:
        image_bytes = base64.b64decode(data_uri.split(",", 1)[1])
    except (ValueError, TypeError):
        return None

    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    return image


def count_detected_faces(image):
    if image is None:
        return 0

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    faces = FACE_CASCADE.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(80, 80),
    )
    return len(_prominent_faces(faces))


def assess_face_capture(signature, image_shape):
    if not signature or not signature.get("box") or not image_shape:
        return {
            "ok": False,
            "error": "Face not detected clearly. Please center your face in the webcam and try again.",
        }

    frame_height, frame_width = image_shape[:2]
    x, y, w, h = signature["box"]
    face_center_x = x + (w / 2.0)
    face_center_y = y + (h / 2.0)
    face_width_ratio = w / float(frame_width or 1)
    face_height_ratio = h / float(frame_height or 1)
    horizontal_offset = abs(face_center_x - (frame_width / 2.0)) / float(frame_width or 1)
    vertical_offset = abs(face_center_y - (frame_height / 2.0)) / float(frame_height or 1)

    if face_width_ratio < 0.18 or face_height_ratio < 0.18:
        return {
            "ok": False,
            "error": "Move closer to the camera so your face fills more of the frame, then try again.",
        }

    if horizontal_offset > 0.20 or vertical_offset > 0.22:
        return {
            "ok": False,
            "error": "Center your face in the camera frame before capturing again.",
        }

    return {
        "ok": True,
        "face_width_ratio": round(face_width_ratio, 4),
        "face_height_ratio": round(face_height_ratio, 4),
        "horizontal_offset": round(horizontal_offset, 4),
        "vertical_offset": round(vertical_offset, 4),
    }


def extract_face_signature(image):
    if image is None:
        return None

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    faces = FACE_CASCADE.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(80, 80),
    )

    if len(faces) == 0:
        return None

    prominent_faces = _prominent_faces(faces)
    if len(prominent_faces) > 1:
        return None

    x, y, w, h = max(faces, key=lambda rect: rect[2] * rect[3])
    face_region = _normalized_face_region(gray, (x, y, w, h))
    if face_region is None:
        return None

    descriptor = cv2.resize(face_region, (32, 32)).astype("float32") / 255.0
    histogram = cv2.calcHist([face_region], [0], None, [32], [0, 256])
    histogram = cv2.normalize(histogram, histogram).flatten()
    gradient_x = cv2.Sobel(face_region, cv2.CV_32F, 1, 0, ksize=3)
    gradient_y = cv2.Sobel(face_region, cv2.CV_32F, 0, 1, ksize=3)
    gradient_magnitude = cv2.magnitude(gradient_x, gradient_y)
    gradient_descriptor = cv2.resize(gradient_magnitude, (16, 16)).astype("float32")
    if np.max(gradient_descriptor) > 0:
        gradient_descriptor /= float(np.max(gradient_descriptor))
    lbp_histogram = _lbp_histogram(face_region)
    face_image = cv2.resize(face_region, (FACE_IMAGE_SIZE, FACE_IMAGE_SIZE))
    embedding = []

    if face_recognition is not None:
        try:
            locations = face_recognition.face_locations(rgb, model="hog")
            if locations:
                encoding_candidates = face_recognition.face_encodings(rgb, known_face_locations=locations)
                if encoding_candidates:
                    top, right, bottom, left = max(
                        locations,
                        key=lambda item: max(0, item[2] - item[0]) * max(0, item[1] - item[3]),
                    )
                    best_encoding = encoding_candidates[locations.index((top, right, bottom, left))]
                    embedding = np.asarray(best_encoding, dtype=np.float32).round(6).tolist()
        except Exception:
            embedding = []

    return {
        "box": [int(x), int(y), int(w), int(h)],
        "vector": descriptor.flatten().round(6).tolist(),
        "histogram": histogram.round(6).tolist(),
        "gradient_vector": gradient_descriptor.flatten().round(6).tolist(),
        "lbp_histogram": lbp_histogram.round(6).tolist(),
        "face_image": face_image.flatten().tolist(),
        "face_shape": [FACE_IMAGE_SIZE, FACE_IMAGE_SIZE],
        "embedding": embedding,
    }


def get_face_embedding_distance(reference_signature, probe_signature):
    if not reference_signature or not probe_signature:
        return None

    reference_embedding = np.asarray(reference_signature.get("embedding", []), dtype=np.float32)
    probe_embedding = np.asarray(probe_signature.get("embedding", []), dtype=np.float32)
    if (
        reference_embedding.size == 0
        or probe_embedding.size == 0
        or reference_embedding.shape != probe_embedding.shape
    ):
        return None

    return float(np.linalg.norm(reference_embedding - probe_embedding))


def get_face_template_similarity(reference_signature, probe_signature):
    if not reference_signature or not probe_signature:
        return None

    reference_face = _signature_face_image(reference_signature)
    probe_face = _signature_face_image(probe_signature)
    if reference_face is None or probe_face is None or reference_face.shape != probe_face.shape:
        return None

    mean_delta = np.mean(
        np.abs(reference_face.astype(np.float32) - probe_face.astype(np.float32))
    ) / 255.0
    return float(max(0.0, min(1.0, 1.0 - mean_delta)))


def get_face_correlation_similarity(reference_signature, probe_signature):
    if not reference_signature or not probe_signature:
        return None

    reference_face = _signature_face_image(reference_signature)
    probe_face = _signature_face_image(probe_signature)
    if reference_face is None or probe_face is None or reference_face.shape != probe_face.shape:
        return None

    correlation = float(
        cv2.matchTemplate(
            reference_face.astype(np.float32),
            probe_face.astype(np.float32),
            cv2.TM_CCOEFF_NORMED,
        )[0][0]
    )
    return float(max(0.0, min(1.0, (correlation + 1.0) / 2.0)))


def get_face_lbph_confidence(reference_signature, probe_signature):
    if not LBPH_AVAILABLE or not reference_signature or not probe_signature:
        return None

    reference_face = _signature_face_image(reference_signature)
    probe_face = _signature_face_image(probe_signature)
    if reference_face is None or probe_face is None or reference_face.shape != probe_face.shape:
        return None

    training_images = [
        reference_face,
        cv2.equalizeHist(reference_face),
        cv2.GaussianBlur(reference_face, (3, 3), 0),
        cv2.convertScaleAbs(reference_face, alpha=1.0, beta=10),
        cv2.convertScaleAbs(reference_face, alpha=1.0, beta=-10),
    ]
    labels = np.zeros(len(training_images), dtype=np.int32)

    recognizer = cv2.face.LBPHFaceRecognizer_create(radius=1, neighbors=8, grid_x=8, grid_y=8)
    recognizer.train(training_images, labels)
    predicted_label, confidence = recognizer.predict(probe_face)
    if predicted_label != 0:
        return float("inf")
    return float(confidence)


def verify_face_match(reference_signature, probe_signature):
    similarity = compare_face_signatures(reference_signature, probe_signature)
    embedding_distance = get_face_embedding_distance(reference_signature, probe_signature)
    template_similarity = get_face_template_similarity(reference_signature, probe_signature)
    correlation_similarity = get_face_correlation_similarity(reference_signature, probe_signature)
    lbph_confidence = get_face_lbph_confidence(reference_signature, probe_signature)

    if embedding_distance is not None:
        verified = (
            embedding_distance <= 0.47
            and (template_similarity is None or template_similarity >= 0.62)
            and (correlation_similarity is None or correlation_similarity >= 0.70)
        )
    else:
        # When dlib embeddings are unavailable, rely on the visual template checks.
        # Requiring LBPH or an unusually high aggregate score causes false rejections
        # for genuine students whose live capture differs slightly from registration.
        has_visual_match = (
            template_similarity is not None
            and template_similarity >= 0.62
            and correlation_similarity is not None
            and correlation_similarity >= 0.68
            and similarity >= 0.68
        )
        verified = (
            has_visual_match
            and (
                lbph_confidence is None
                or lbph_confidence <= 76.0
                or similarity >= 0.72
            )
        )

    return {
        "verified": bool(verified),
        "match_score": round(similarity, 4),
        "face_distance": round(embedding_distance, 4) if embedding_distance is not None else None,
        "template_similarity": round(template_similarity, 4) if template_similarity is not None else None,
        "correlation_similarity": round(correlation_similarity, 4) if correlation_similarity is not None else None,
        "lbph_confidence": round(lbph_confidence, 4) if lbph_confidence not in (None, float("inf")) else None,
        "used_embeddings": embedding_distance is not None,
    }


def compare_face_signatures(reference_signature, probe_signature):
    if not reference_signature or not probe_signature:
        return 0.0

    reference_vector = np.asarray(reference_signature.get("vector", []), dtype=np.float32)
    probe_vector = np.asarray(probe_signature.get("vector", []), dtype=np.float32)
    reference_histogram = np.asarray(reference_signature.get("histogram", []), dtype=np.float32)
    probe_histogram = np.asarray(probe_signature.get("histogram", []), dtype=np.float32)
    reference_gradient = np.asarray(reference_signature.get("gradient_vector", []), dtype=np.float32)
    probe_gradient = np.asarray(probe_signature.get("gradient_vector", []), dtype=np.float32)
    reference_lbp = np.asarray(reference_signature.get("lbp_histogram", []), dtype=np.float32)
    probe_lbp = np.asarray(probe_signature.get("lbp_histogram", []), dtype=np.float32)
    reference_embedding = np.asarray(reference_signature.get("embedding", []), dtype=np.float32)
    probe_embedding = np.asarray(probe_signature.get("embedding", []), dtype=np.float32)
    template_similarity = get_face_template_similarity(reference_signature, probe_signature)
    correlation_similarity = get_face_correlation_similarity(reference_signature, probe_signature)

    has_legacy_features = (
        reference_vector.size > 0
        and probe_vector.size > 0
        and reference_histogram.size > 0
        and probe_histogram.size > 0
        and reference_gradient.size > 0
        and probe_gradient.size > 0
        and reference_lbp.size > 0
        and probe_lbp.size > 0
    )
    has_embeddings = (
        reference_embedding.size > 0
        and probe_embedding.size > 0
        and reference_embedding.shape == probe_embedding.shape
    )

    if not has_legacy_features and not has_embeddings:
        return 0.0

    legacy_score = None
    if has_legacy_features:
        cosine_similarity = _cosine_similarity(reference_vector, probe_vector)
        gradient_similarity = _cosine_similarity(reference_gradient, probe_gradient)
        histogram_similarity = float(
            cv2.compareHist(reference_histogram, probe_histogram, cv2.HISTCMP_CORREL)
        )
        histogram_similarity = max(min((histogram_similarity + 1.0) / 2.0, 1.0), 0.0)
        lbp_similarity = float(cv2.compareHist(reference_lbp, probe_lbp, cv2.HISTCMP_CORREL))
        lbp_similarity = max(min((lbp_similarity + 1.0) / 2.0, 1.0), 0.0)

        if cosine_similarity < 0.82 or gradient_similarity < 0.72 or lbp_similarity < 0.70:
            legacy_score = max(
                0.0,
                (cosine_similarity * 0.45)
                + (gradient_similarity * 0.25)
                + (histogram_similarity * 0.15)
                + (lbp_similarity * 0.15)
                - 0.18
            )
        else:
            legacy_score = (
                (cosine_similarity * 0.4)
                + (gradient_similarity * 0.25)
                + (histogram_similarity * 0.15)
                + (lbp_similarity * 0.2)
            )
        if template_similarity is not None:
            legacy_score = (legacy_score * 0.75) + (template_similarity * 0.25)
        if correlation_similarity is not None:
            legacy_score = (legacy_score * 0.8) + (correlation_similarity * 0.2)

    if has_embeddings:
        embedding_distance = get_face_embedding_distance(reference_signature, probe_signature) or 1.0
        embedding_score = max(0.0, min(1.0, 1.0 - embedding_distance))

        if legacy_score is None:
            return round(embedding_score, 4)

        return round((embedding_score * 0.75) + (legacy_score * 0.25), 4)

    return round(legacy_score or 0.0, 4)

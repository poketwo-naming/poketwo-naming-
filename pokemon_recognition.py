"""Pokémon spawn image recognition using a compact ONNX encoder."""

from collections import deque
from pathlib import Path
from time import perf_counter

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageFilter, ImageOps


IMAGE_SIZE = 224
RESIZE_SIZE = 232
MEAN = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
STD = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]
REFINEMENT_MATCH_THRESHOLD = 0.96
REPORTED_REFERENCE_MATCH_THRESHOLD = 0.98
REPORTED_PIXEL_MATCH_THRESHOLD = 4.0
FORM_FOCUSED_REFINEMENT_MATCH_THRESHOLD = 0.94
MOUSE_REFINEMENT_MATCH_THRESHOLD = 0.90
MOUSE_REFINEMENT_CLASSES = ("Tandemaus", "Maushold", "Family of Three Maushold")
PALAFIN_MIN_BLOB_PIXELS = 25
PALAFIN_RING_INNER_RADIUS = 1
PALAFIN_RING_OUTER_RADIUS = 7
PALAFIN_GREY_RING_THRESHOLD = 0.8
SILVALLY_COLOR_PIXEL_THRESHOLD = 100
SILVALLY_ELECTRIC_YELLOW_RATIO_THRESHOLD = 0.01
FORM_FOCUSED_CLASSES = (
    "Arceus",
    "Bug Arceus",
    "Dark Arceus",
    "Dragon Arceus",
    "Electric Arceus",
    "Fairy Arceus",
    "Fighting Arceus",
    "Fire Arceus",
    "Flying Arceus",
    "Ghost Arceus",
    "Grass Arceus",
    "Ground Arceus",
    "Ice Arceus",
    "Poison Arceus",
    "Psychic Arceus",
    "Rock Arceus",
    "Steel Arceus",
    "Water Arceus",
    "Autumn Deerling",
    "Deerling",
    "Summer Deerling",
    "Winter Deerling",
)
FOCUSED_CROP_CLASSES = (
    "Finizen",
    "Palafin",
    "Hero Palafin",
    "Squawkabilly",
    "Blue Plumage Squawkabilly",
    "White Plumage Squawkabilly",
    "Yellow Plumage Squawkabilly",
)


def _preprocess_rgb(image: Image.Image) -> np.ndarray:
    scale = RESIZE_SIZE / min(image.size)
    resized_size = (
        round(image.width * scale),
        round(image.height * scale),
    )
    image = image.resize(resized_size, Image.Resampling.BILINEAR)
    left = (image.width - IMAGE_SIZE) // 2
    top = (image.height - IMAGE_SIZE) // 2
    image = image.crop(
        (left, top, left + IMAGE_SIZE, top + IMAGE_SIZE)
    )
    pixels = np.asarray(image, dtype=np.float32).transpose(2, 0, 1) / 255
    return ((pixels - MEAN) / STD).astype(np.float32)


def preprocess(image: Image.Image) -> np.ndarray:
    """Match the MobileNet preprocessing used while training."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    return _preprocess_rgb(image)


def _preprocess_focused_rgb(image: Image.Image) -> np.ndarray:
    crop_side = max(1, round(min(image.size) * 0.7))
    left = (image.width - crop_side) // 2
    top = (image.height - crop_side) // 2
    focused = image.crop((left, top, left + crop_side, top + crop_side))
    return _preprocess_rgb(focused)


def _preprocess_form_focused_rgb(image: Image.Image) -> np.ndarray:
    crop_side = max(1, round(min(image.size) * 0.65))
    left = (image.width - crop_side) // 2
    top = round((image.height - crop_side) * 0.65)
    top = max(0, min(image.height - crop_side, top))
    focused = image.crop((left, top, left + crop_side, top + crop_side))
    return _preprocess_rgb(focused)


def _has_palafin_mark(image: Image.Image) -> bool:
    hsv = np.asarray(image.convert("HSV"), dtype=np.float32)
    hue, saturation, value = hsv.transpose(2, 0, 1)
    hue *= 360 / 255
    saturation /= 255
    value /= 255
    pink = (
        ((hue >= 300) | (hue <= 20))
        & (saturation > 0.12)
        & (value > 0.45)
    )
    belly_grey = (saturation < 0.22) & (value >= 0.42) & (value <= 0.85)

    remaining = pink.copy()
    height, width = pink.shape
    while np.any(remaining):
        start_y, start_x = np.argwhere(remaining)[0]
        remaining[start_y, start_x] = False
        queue = deque([(int(start_y), int(start_x))])
        points = []
        while queue:
            y, x = queue.popleft()
            points.append((y, x))
            for next_y in range(max(0, y - 1), min(height, y + 2)):
                for next_x in range(max(0, x - 1), min(width, x + 2)):
                    if remaining[next_y, next_x]:
                        remaining[next_y, next_x] = False
                        queue.append((next_y, next_x))

        if len(points) < PALAFIN_MIN_BLOB_PIXELS:
            continue

        ys, xs = np.asarray(points, dtype=np.int64).T
        crop_left = max(0, int(xs.min()) - PALAFIN_RING_OUTER_RADIUS)
        crop_top = max(0, int(ys.min()) - PALAFIN_RING_OUTER_RADIUS)
        crop_right = min(width, int(xs.max()) + PALAFIN_RING_OUTER_RADIUS + 1)
        crop_bottom = min(height, int(ys.max()) + PALAFIN_RING_OUTER_RADIUS + 1)
        blob = np.zeros(
            (crop_bottom - crop_top, crop_right - crop_left), dtype=np.uint8
        )
        blob[ys - crop_top, xs - crop_left] = 255
        blob_image = Image.fromarray(blob)
        outer = np.asarray(
            blob_image.filter(
                ImageFilter.MaxFilter(PALAFIN_RING_OUTER_RADIUS * 2 + 1)
            )
        )
        inner = np.asarray(
            blob_image.filter(
                ImageFilter.MaxFilter(PALAFIN_RING_INNER_RADIUS * 2 + 1)
            )
        )
        ring = (outer > 0) & (inner == 0)
        if np.any(ring):
            grey_ratio = np.mean(
                belly_grey[crop_top:crop_bottom, crop_left:crop_right][ring]
            )
            if grey_ratio >= PALAFIN_GREY_RING_THRESHOLD:
                return True
    return False


def _silvally_color_form(image: Image.Image) -> str | None:
    image = ImageOps.exif_transpose(image).convert("RGB")
    pixels = np.asarray(
        ImageOps.fit(image, (IMAGE_SIZE, IMAGE_SIZE), method=Image.Resampling.BILINEAR),
        dtype=np.int16,
    )[30:194, 35:189]
    red, green, blue = pixels.transpose(2, 0, 1)
    colored = (red > 70) & (blue > 60) & (red > green + 25) & (blue > green + 20)
    pink = int(np.count_nonzero(colored & (red > blue + 15)))
    purple = int(np.count_nonzero(colored & (blue > red + 15)))
    if pink >= SILVALLY_COLOR_PIXEL_THRESHOLD and pink > 3 * purple:
        return "Psychic Silvally"
    if purple >= SILVALLY_COLOR_PIXEL_THRESHOLD and purple > 3 * pink:
        return "Poison Silvally"


def _silvally_electric_color_form(image: Image.Image) -> str | None:
    image = ImageOps.exif_transpose(image).convert("RGB")
    hsv = np.asarray(image.convert("HSV"))
    height, width = hsv.shape[:2]
    rows, columns = np.mgrid[:height, :width]
    neutral = (
        (hsv[:, :, 1] < 40)
        & (hsv[:, :, 2] > 20)
        & (hsv[:, :, 2] < 250)
        & (columns > width * 0.15)
        & (columns < width * 0.85)
        & (rows > height * 0.04)
        & (rows < height * 0.96)
    )
    ys, xs = np.where(neutral)
    if len(xs) >= 20:
        x_padding = round((xs.max() - xs.min() + 1) * 0.1)
        y_padding = round((ys.max() - ys.min() + 1) * 0.1)
        image = image.crop(
            (
                max(0, xs.min() - x_padding),
                max(0, ys.min() - y_padding),
                min(width, xs.max() + 1 + x_padding),
                min(height, ys.max() + 1 + y_padding),
            )
        )
    yellow_hsv = np.asarray(
        ImageOps.fit(image, (128, 128), method=Image.Resampling.BILINEAR).convert(
            "HSV"
        )
    )
    hue, saturation, value = yellow_hsv.transpose(2, 0, 1)
    yellow_ratio = np.mean(
        (hue >= 25) & (hue <= 45) & (saturation > 40) & (value > 70)
    )
    if yellow_ratio >= SILVALLY_ELECTRIC_YELLOW_RATIO_THRESHOLD:
        return "Electric Silvally"
    return None


def preprocess_focused(image: Image.Image) -> np.ndarray:
    """Zoom the centered Pokémon for fine-grained lookalike recognition."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    return _preprocess_focused_rgb(image)


def preprocess_form_focused(image: Image.Image) -> np.ndarray:
    """Focus on lower body details used to distinguish seasonal and Arceus forms."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    return _preprocess_form_focused_rgb(image)


def preprocess_mouse(image: Image.Image) -> np.ndarray:
    """Reduce background influence when distinguishing the white mouse sprites."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    pixels = np.asarray(image).copy()
    colors = pixels.astype(np.int16)
    white = (colors.min(axis=2) > 165) & (
        colors.max(axis=2) - colors.min(axis=2) < 28
    )
    pixels[~white] = 100
    return _preprocess_rgb(Image.fromarray(pixels))


class PokemonImageRecognizer:
    """Classify Pokémon images with transfer-learned class centroids."""

    def __init__(
        self,
        model_path: str | Path = "pokemon_image_model.npz",
        encoder_path: str | Path = "pokemon_image_encoder.onnx",
        refinement_path: str | Path = "pokemon_image_refinements.npz",
    ):
        self.model_path = Path(model_path)
        self.encoder_path = Path(encoder_path)
        # A small encoder is faster without a large per-session CPU thread pool.
        session_options = ort.SessionOptions()
        session_options.intra_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(self.encoder_path),
            sess_options=session_options,
            providers=["CPUExecutionProvider"],
        )
        self.input_name = self.session.get_inputs()[0].name

        with np.load(self.model_path, allow_pickle=False) as model:
            self.centroids = model["centroids"]
            self.classes = model["classes"]
            self.calibration_coefficient = float(model["calibration_coefficient"])
            self.calibration_intercept = float(model["calibration_intercept"])
            self.training_samples = int(model["training_samples"])
            self.validation_accuracy = float(model["validation_accuracy"])
        with np.load(refinement_path, allow_pickle=False) as refinements:
            self.refinement_embeddings = refinements["embeddings"].astype(
                np.float32
            )
            self.refinement_labels = refinements["labels"]
            self.refinement_classes = refinements["classes"]
            self.reported_embeddings = (
                refinements["reported_embeddings"].astype(np.float32)
                if "reported_embeddings" in refinements.files
                else np.empty((0, self.centroids.shape[1]), dtype=np.float32)
            )
            self.reported_labels = (
                refinements["reported_labels"].astype(np.int64)
                if "reported_labels" in refinements.files
                else np.empty(0, dtype=np.int64)
            )
            self.reported_pixels = (
                refinements["reported_pixels"].astype(np.int16)
                if "reported_pixels" in refinements.files
                else np.empty((0, 40, 64, 3), dtype=np.int16)
            )
            self.reported_pixel_labels = (
                refinements["reported_pixel_labels"].astype(np.int64)
                if "reported_pixel_labels" in refinements.files
                else np.empty(0, dtype=np.int64)
            )
            self.focused_centroids = (
                refinements["focused_centroids"].astype(np.float32)
                if "focused_centroids" in refinements.files
                else np.empty((0, self.centroids.shape[1]), dtype=np.float32)
            )
            self.focused_class_ids = (
                refinements["focused_class_ids"].astype(np.int64)
                if "focused_class_ids" in refinements.files
                else np.empty(0, dtype=np.int64)
            )
            self.form_focused_centroids = (
                refinements["form_focused_centroids"].astype(np.float32)
                if "form_focused_centroids" in refinements.files
                else np.empty((0, self.centroids.shape[1]), dtype=np.float32)
            )
            self.form_focused_class_ids = (
                refinements["form_focused_class_ids"].astype(np.int64)
                if "form_focused_class_ids" in refinements.files
                else np.empty(0, dtype=np.int64)
            )
            self.mouse_embeddings = (
                refinements["mouse_embeddings"].astype(np.float32)
                if "mouse_embeddings" in refinements.files
                else np.empty((0, self.centroids.shape[1]), dtype=np.float32)
            )
            self.mouse_labels = (
                refinements["mouse_labels"].astype(np.int64)
                if "mouse_labels" in refinements.files
                else np.empty(0, dtype=np.int64)
            )
        self.refinement_class_ids = {
            int(label) for label in np.unique(self.refinement_labels)
        }
        self.focused_class_id_set = set(self.focused_class_ids.tolist())
        self.form_focused_class_id_set = set(self.form_focused_class_ids.tolist())

    def recognize(self, image: Image.Image) -> tuple[str, float, float]:
        """Return the Pokémon class, calibrated confidence, and elapsed seconds."""
        started = perf_counter()
        image = ImageOps.exif_transpose(image).convert("RGB")
        input_tensor = np.expand_dims(_preprocess_rgb(image), axis=0)
        outputs = self.session.run(None, {self.input_name: input_tensor})
        embedding = np.asarray(outputs[0])[0]
        embedding = embedding / max(float(np.linalg.norm(embedding)), 1e-8)
        scores = np.einsum("ij,j->i", self.centroids, embedding)
        top_two = np.argpartition(scores, -2)[-2:]
        second_best, best = top_two[np.argsort(scores[top_two])]
        predicted_name = str(self.classes[best])
        reported_scores = self.reported_embeddings @ embedding
        if (
            len(reported_scores)
            and float(np.max(reported_scores)) >= REPORTED_REFERENCE_MATCH_THRESHOLD
        ):
            reported_best = int(np.argmax(reported_scores))
            reported_label = int(self.reported_labels[reported_best])
            predicted_name = str(self.classes[reported_label])
            competing_reference_scores = reported_scores[
                self.reported_labels != reported_label
            ]
            competing_score = float(
                np.max(scores[np.arange(len(scores)) != reported_label])
            )
            if len(competing_reference_scores):
                competing_score = max(
                    competing_score, float(np.max(competing_reference_scores))
                )
            margin = float(reported_scores[reported_best] - competing_score)
        elif int(best) in self.form_focused_class_id_set:
            use_form_focused = True
            if int(best) in self.refinement_class_ids:
                refinement_scores = np.einsum(
                    "ij,j->i", self.refinement_embeddings, embedding
                )
                if (
                    float(np.max(refinement_scores))
                    >= FORM_FOCUSED_REFINEMENT_MATCH_THRESHOLD
                ):
                    sorted_indexes = np.argsort(refinement_scores)[::-1]
                    refined_label = int(self.refinement_labels[sorted_indexes[0]])
                    other_label_score = next(
                        float(refinement_scores[index])
                        for index in sorted_indexes
                        if self.refinement_labels[index] != refined_label
                    )
                    predicted_name = str(self.classes[refined_label])
                    margin = float(
                        refinement_scores[sorted_indexes[0]] - other_label_score
                    )
                    use_form_focused = False
            if use_form_focused:
                form_focused_tensor = np.expand_dims(
                    _preprocess_form_focused_rgb(image),
                    axis=0,
                )
                form_focused_outputs = self.session.run(
                    None,
                    {self.input_name: form_focused_tensor},
                )
                form_focused_embedding = np.asarray(form_focused_outputs[0])[0]
                form_focused_embedding /= max(
                    float(np.linalg.norm(form_focused_embedding)),
                    1e-8,
                )
                form_focused_scores = (
                    self.form_focused_centroids @ form_focused_embedding
                )
                form_focused_order = np.argsort(form_focused_scores)[::-1]
                form_focused_best = int(form_focused_order[0])
                predicted_name = str(
                    self.classes[self.form_focused_class_ids[form_focused_best]]
                )
                margin = float(
                    form_focused_scores[form_focused_order[0]]
                    - form_focused_scores[form_focused_order[1]]
                )
        elif int(best) in self.focused_class_id_set:
            focused_tensor = np.expand_dims(_preprocess_focused_rgb(image), axis=0)
            focused_outputs = self.session.run(
                None,
                {self.input_name: focused_tensor},
            )
            focused_embedding = np.asarray(focused_outputs[0])[0]
            focused_embedding /= max(float(np.linalg.norm(focused_embedding)), 1e-8)
            focused_scores = self.focused_centroids @ focused_embedding
            focused_order = np.argsort(focused_scores)[::-1]
            focused_best = int(focused_order[0])
            predicted_name = str(self.classes[self.focused_class_ids[focused_best]])
            margin = float(
                focused_scores[focused_order[0]] - focused_scores[focused_order[1]]
            )
        elif len(self.refinement_labels):
            refinement_scores = np.einsum(
                "ij,j->i", self.refinement_embeddings, embedding
            )
            if (
                best in self.refinement_class_ids
                or float(np.max(refinement_scores)) >= REFINEMENT_MATCH_THRESHOLD
            ):
                sorted_indexes = np.argsort(refinement_scores)[::-1]
                refined_label = int(self.refinement_labels[sorted_indexes[0]])
                predicted_name = str(self.classes[refined_label])
                other_label_score = next(
                    float(refinement_scores[index])
                    for index in sorted_indexes
                    if self.refinement_labels[index] != refined_label
                )
                margin = float(
                    refinement_scores[sorted_indexes[0]] - other_label_score
                )
            else:
                margin = float(scores[best] - scores[second_best])
        else:
            margin = float(scores[best] - scores[second_best])
        if predicted_name in MOUSE_REFINEMENT_CLASSES and len(self.mouse_labels):
            mouse_tensor = np.expand_dims(preprocess_mouse(image), axis=0)
            mouse_embedding = np.asarray(
                self.session.run(None, {self.input_name: mouse_tensor})[0]
            )[0]
            mouse_embedding /= max(float(np.linalg.norm(mouse_embedding)), 1e-8)
            mouse_scores = self.mouse_embeddings @ mouse_embedding
            mouse_order = np.argsort(mouse_scores)[::-1]
            if float(mouse_scores[mouse_order[0]]) >= MOUSE_REFINEMENT_MATCH_THRESHOLD:
                mouse_label = int(self.mouse_labels[mouse_order[0]])
                other_score = next(
                    float(mouse_scores[index])
                    for index in mouse_order
                    if self.mouse_labels[index] != mouse_label
                )
                predicted_name = str(self.classes[mouse_label])
                margin = float(mouse_scores[mouse_order[0]] - other_score)
        color_override = False
        if predicted_name.endswith("Silvally"):
            color_form = _silvally_electric_color_form(image)
            if (
                color_form is None
                and predicted_name in ("Psychic Silvally", "Poison Silvally")
            ):
                color_form = _silvally_color_form(image)
            if color_form is not None and color_form != predicted_name:
                predicted_name = color_form
                color_override = True
        if predicted_name in ("Finizen", "Palafin"):
            try:
                mark_name = "Palafin" if _has_palafin_mark(image) else "Finizen"
            except (MemoryError, OSError, RuntimeError, TypeError, ValueError) as error:
                print(
                    "Could not apply Palafin mark check; keeping the model "
                    f"prediction: {type(error).__name__}: {error}"
                )
            else:
                if mark_name != predicted_name:
                    predicted_name = mark_name
                    margin = -margin
        logit = self.calibration_coefficient * margin + self.calibration_intercept
        confidence = float(100 / (1 + np.exp(-np.clip(logit, -30, 30))))
        if color_override:
            confidence = min(confidence, 50.0)
        if (
            len(self.reported_pixel_labels)
            and abs(image.width / image.height - 1.6) < 0.03
        ):
            pixels = np.asarray(image.resize((64, 40)), dtype=np.int16)
            differences = np.abs(self.reported_pixels - pixels)
            overall = differences.mean(axis=(1, 2, 3))
            center = differences[:, 5:35, 16:48].mean(axis=(1, 2, 3))
            matches = np.flatnonzero(
                (overall < REPORTED_PIXEL_MATCH_THRESHOLD)
                & (center < REPORTED_PIXEL_MATCH_THRESHOLD)
            )
            if len(matches):
                match = int(matches[np.argmin(overall[matches])])
                matched_name = str(self.classes[self.reported_pixel_labels[match]])
                if matched_name != predicted_name:
                    predicted_name = matched_name
                    confidence = min(confidence, 50.0)
        return predicted_name, confidence, perf_counter() - started

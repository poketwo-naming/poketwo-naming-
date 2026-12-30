#!/usr/bin/env python3
"""Build nearest-neighbour refinement embeddings for commonly confused Pokémon.

When the main classifier predicts one of these classes, the bot re-checks the
image against every stored example of all of them.
"""

import argparse
from pathlib import Path
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pokemon_recognition import (  # noqa: E402
    FORM_FOCUSED_CLASSES,
    FOCUSED_CROP_CLASSES,
    MOUSE_REFINEMENT_CLASSES,
    PokemonImageRecognizer,
    preprocess,
    preprocess_focused,
    preprocess_form_focused,
    preprocess_mouse,
)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
REPORTED_IMAGES = (
    ("venipede.png", "Venipede"),
    ("scyther.png", "Scyther"),
    ("reported-pyroar.png", "Pyroar"),
    ("reported-dipplin.png", "Dipplin"),
    ("reported-alolan-meowth.png", "Alolan Meowth"),
    ("reported-smoliv.png", "Smoliv"),
    ("reported-smearguru.png", "Smearguru"),
    ("reported-smearguru-corrected.png", "Smearguru"),
    ("reported-venipede.png", "Venipede"),
    ("reported-salandit.png", "Salandit"),
    ("reported-trevenant.png", "Trevenant"),
    ("reported-kubfu.png", "Kubfu"),
    ("reported-luxray.png", "Luxray"),
    ("reported-trevenant-new.png", "Trevenant"),
    ("reported-herdier.png", "Herdier"),
)
REPORTED_PIXEL_IMAGES = (
    "reported-pyroar.png",
    "reported-dipplin.png",
    "reported-alolan-meowth.png",
    "reported-smoliv.png",
    "reported-smearguru.png",
    "reported-smearguru-corrected.png",
    "reported-venipede.png",
    "reported-salandit.png",
    "reported-trevenant.png",
    "reported-kubfu.png",
    "reported-luxray.png",
    "reported-trevenant-new.png",
    "reported-herdier.png",
)
DEFAULT_CLASSES = [
    "Alolan Geodude",
    "Alolan Meowth",
    "Alolan Rattata",
    "Applin",
    "Autumn Deerling",
    "Blipbug",
    "Brionne",
    "Cofagrigus",
    "Cyclizar",
    "Deerling",
    "Dipplin",
    "Ducklett",
    "Family of Three Maushold",
    "Geodude",
    "Golduck",
    "Gossifleur",
    "Greavard",
    "Jellicent",
    "Luxray",
    "Lurantis",
    "Malamar",
    "Maushold",
    "Munkidori",
    "Nidoran",
    "Nidoran♂",
    "Noivern",
    "Oinkologne",
    "Pancham",
    "Pikipek",
    "Pyroar",
    "Rattata",
    "Sableye",
    "Shaymin",
    "Smoliv",
    "Summer Deerling",
    "Sylveon",
    "Tandemaus",
    "Trevenant",
    "Winter Deerling",
    "Vullaby",
    "Zygarde",
    *FOCUSED_CROP_CLASSES,
]
DEFAULT_CLASSES.extend(
    name for name in FORM_FOCUSED_CLASSES if name not in DEFAULT_CLASSES
)


def build_reported_references(recognizer):
    class_ids = {str(name): i for i, name in enumerate(recognizer.classes)}
    embeddings, labels = [], []
    root = Path(__file__).resolve().parents[1]
    source = root / "tests" / "fixtures" / "spawns"
    images = [(source / filename, name) for filename, name in REPORTED_IMAGES]
    images.append(
        (root / "event" / "Angel chimecho" / "image copy 8.png", "Angel chimecho")
    )
    for path, name in images:
        with Image.open(path) as image:
            variants = [image] + [
                image.resize((width, round(width * image.height / image.width)))
                for width in (384, 320, 280, 256, 232)
            ]
            variants += [variant.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                         for variant in variants]
            for variant in variants:
                tensor = np.expand_dims(preprocess(variant), axis=0)
                embedding = np.asarray(
                    recognizer.session.run(None, {recognizer.input_name: tensor})[0]
                )[0]
                embedding /= max(float(np.linalg.norm(embedding)), 1e-8)
                embeddings.append(embedding.astype(np.float16))
                labels.append(class_ids[name])
    return np.stack(embeddings), np.asarray(labels, dtype=np.int64)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="pokemon_images/training_data")
    parser.add_argument("--output", default="pokemon_image_refinements.npz")
    parser.add_argument("classes", nargs="*", default=DEFAULT_CLASSES)
    args = parser.parse_args()

    recognizer = PokemonImageRecognizer()
    class_ids = {str(name): i for i, name in enumerate(recognizer.classes)}
    embeddings, labels = [], []
    focused_embeddings, focused_labels = [], []
    form_focused_embeddings, form_focused_labels = [], []
    mouse_embeddings, mouse_labels = [], []
    for name in args.classes:
        folder = Path(args.source) / name
        paths = sorted(
            p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES
        )
        for path in paths:
            with Image.open(path) as image:
                tensor = np.expand_dims(preprocess(image), axis=0)
            embedding = np.asarray(
                recognizer.session.run(None, {recognizer.input_name: tensor})[0]
            )[0]
            embedding = embedding / max(float(np.linalg.norm(embedding)), 1e-8)
            embeddings.append(embedding.astype(np.float16))
            labels.append(class_ids[name])
            if name in FOCUSED_CROP_CLASSES:
                focused_tensor = np.expand_dims(preprocess_focused(image), axis=0)
                focused_embedding = np.asarray(
                    recognizer.session.run(
                        None,
                        {recognizer.input_name: focused_tensor},
                    )[0]
                )[0]
                focused_embedding /= max(
                    float(np.linalg.norm(focused_embedding)),
                    1e-8,
                )
                focused_embeddings.append(focused_embedding.astype(np.float32))
                focused_labels.append(class_ids[name])
            if name in FORM_FOCUSED_CLASSES:
                form_focused_tensor = np.expand_dims(
                    preprocess_form_focused(image),
                    axis=0,
                )
                form_focused_embedding = np.asarray(
                    recognizer.session.run(
                        None,
                        {recognizer.input_name: form_focused_tensor},
                    )[0]
                )[0]
                form_focused_embedding /= max(
                    float(np.linalg.norm(form_focused_embedding)),
                    1e-8,
                )
                form_focused_embeddings.append(
                    form_focused_embedding.astype(np.float32)
                )
                form_focused_labels.append(class_ids[name])
            if name in MOUSE_REFINEMENT_CLASSES:
                mouse_tensor = np.expand_dims(preprocess_mouse(image), axis=0)
                mouse_embedding = np.asarray(
                    recognizer.session.run(
                        None,
                        {recognizer.input_name: mouse_tensor},
                    )[0]
                )[0]
                mouse_embedding /= max(float(np.linalg.norm(mouse_embedding)), 1e-8)
                mouse_embeddings.append(mouse_embedding.astype(np.float16))
                mouse_labels.append(class_ids[name])
        print(f"{name}: {len(paths)} images")

    focused_class_ids = np.asarray(
        [class_ids[name] for name in FOCUSED_CROP_CLASSES if name in args.classes],
        dtype=np.int64,
    )
    if len(focused_class_ids) < 2:
        focused_class_ids = np.empty(0, dtype=np.int64)
    if len(focused_class_ids) >= 2 and focused_embeddings:
        focused_embeddings_array = np.stack(focused_embeddings)
        focused_labels_array = np.asarray(focused_labels, dtype=np.int64)
        focused_centroids = np.stack(
            [
                focused_embeddings_array[focused_labels_array == class_id].mean(axis=0)
                for class_id in focused_class_ids
            ]
        )
        focused_centroids /= np.maximum(
            np.linalg.norm(focused_centroids, axis=1, keepdims=True),
            1e-8,
        )
    else:
        focused_centroids = np.empty((0, recognizer.centroids.shape[1]), dtype=np.float32)

    form_focused_class_ids = np.asarray(
        [
            class_ids[name]
            for name in FORM_FOCUSED_CLASSES
            if name in args.classes
        ],
        dtype=np.int64,
    )
    if len(form_focused_class_ids) < 2:
        form_focused_class_ids = np.empty(0, dtype=np.int64)
    if len(form_focused_class_ids) >= 2 and form_focused_embeddings:
        form_focused_embeddings_array = np.stack(form_focused_embeddings)
        form_focused_labels_array = np.asarray(
            form_focused_labels,
            dtype=np.int64,
        )
        form_focused_centroids = np.stack(
            [
                form_focused_embeddings_array[
                    form_focused_labels_array == class_id
                ].mean(axis=0)
                for class_id in form_focused_class_ids
            ]
        )
        form_focused_centroids /= np.maximum(
            np.linalg.norm(form_focused_centroids, axis=1, keepdims=True),
            1e-8,
        )
    else:
        form_focused_centroids = np.empty(
            (0, recognizer.centroids.shape[1]),
            dtype=np.float32,
        )

    if set(MOUSE_REFINEMENT_CLASSES).issubset(args.classes) and len(
        set(mouse_labels)
    ) != len(MOUSE_REFINEMENT_CLASSES):
        raise ValueError("Mouse refinement requires images for every mouse class")

    reported_embeddings, reported_labels = build_reported_references(recognizer)
    reported_pixels = []
    reported_pixel_labels = []
    source = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "spawns"
    for filename, name in REPORTED_IMAGES:
        if filename in REPORTED_PIXEL_IMAGES:
            with Image.open(source / filename) as image:
                reported_pixels.append(
                    np.asarray(image.convert("RGB").resize((64, 40)))
                )
            reported_pixel_labels.append(class_ids[name])
    np.savez_compressed(
        args.output,
        embeddings=np.stack(embeddings),
        labels=np.asarray(labels),
        classes=recognizer.classes,
        reported_embeddings=reported_embeddings,
        reported_labels=reported_labels,
        reported_pixels=np.stack(reported_pixels),
        reported_pixel_labels=np.asarray(reported_pixel_labels, dtype=np.int64),
        focused_centroids=focused_centroids,
        focused_class_ids=focused_class_ids,
        form_focused_centroids=form_focused_centroids,
        form_focused_class_ids=form_focused_class_ids,
        mouse_embeddings=(
            np.stack(mouse_embeddings)
            if set(MOUSE_REFINEMENT_CLASSES).issubset(args.classes)
            else np.empty((0, recognizer.centroids.shape[1]), dtype=np.float16)
        ),
        mouse_labels=(
            np.asarray(mouse_labels, dtype=np.int64)
            if set(MOUSE_REFINEMENT_CLASSES).issubset(args.classes)
            else np.empty(0, dtype=np.int64)
        ),
    )


if __name__ == "__main__":
    main()

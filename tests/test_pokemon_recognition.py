import math
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from pokemon_recognition import PokemonImageRecognizer, preprocess, preprocess_mouse


class EventReferenceTests(unittest.TestCase):
    def test_angel_chimecho_reference_corrects_a_wrong_centroid(self):
        recognizer = PokemonImageRecognizer()
        class_id = list(recognizer.classes).index("Angel chimecho")
        recognizer.centroids[class_id] = 0
        image_path = (
            Path(__file__).resolve().parents[1]
            / "event" / "Angel chimecho" / "image copy 8.png"
        )
        with Image.open(image_path) as image:
            for width in (image.width, 320):
                variant = image.resize((width, round(width * image.height / image.width)))
                with self.subTest(width=width):
                    self.assertEqual(recognizer.recognize(variant)[0], "Angel chimecho")


class PokemonRecognitionTests(unittest.TestCase):
    def setUp(self):
        self.recognizer = PokemonImageRecognizer.__new__(PokemonImageRecognizer)
        self.recognizer.input_name = "image"
        self.recognizer.session = Mock()
        self.recognizer.session.run.return_value = [
            np.array([[1.0, 0.0]], dtype=np.float32)
        ]
        self.recognizer.classes = np.array(["First", "Second", "Third"])
        self.recognizer.centroids = np.array(
            [[0.9, 0.0], [0.8, 0.0], [0.3, 0.0]], dtype=np.float32
        )
        self.recognizer.refinement_class_ids = set()
        self.recognizer.refinement_labels = np.array([], dtype=np.int64)
        self.recognizer.reported_embeddings = np.empty((0, 2), dtype=np.float32)
        self.recognizer.reported_labels = np.array([], dtype=np.int64)
        self.recognizer.reported_pixels = np.empty((0, 40, 64, 3), dtype=np.int16)
        self.recognizer.reported_pixel_labels = np.array([], dtype=np.int64)
        self.recognizer.mouse_labels = np.array([], dtype=np.int64)
        self.recognizer.focused_class_id_set = set()
        self.recognizer.form_focused_class_id_set = set()
        self.recognizer.calibration_coefficient = 2.0
        self.recognizer.calibration_intercept = -1.0
        self.image = Image.new("RGB", (224, 224))

    def assert_prediction(self, expected_name, margin):
        name, confidence, elapsed = self.recognizer.recognize(self.image)
        self.assertEqual(name, expected_name)
        self.assertAlmostEqual(confidence, 100 / (1 + math.exp(1 - 2 * margin)), places=5)
        self.assertGreaterEqual(elapsed, 0)

    def test_centroid_prediction_and_confidence(self):
        self.assert_prediction("First", 0.1)

    def test_close_reported_reference_overrides_wrong_centroid(self):
        self.recognizer.reported_embeddings = np.array(
            [[0.99, 0.0], [0.7, 0.0]], dtype=np.float32
        )
        self.recognizer.reported_labels = np.array([1, 2])
        self.assert_prediction("Second", 0.09)

    def test_distant_reported_reference_keeps_centroid_prediction(self):
        self.recognizer.reported_embeddings = np.array(
            [[0.97, 0.0]], dtype=np.float32
        )
        self.recognizer.reported_labels = np.array([1])
        self.assert_prediction("First", 0.1)

    def test_pixel_reference_requires_matching_center(self):
        image = Image.new("RGB", (320, 200), "white")
        reference = np.full((40, 64, 3), 255, dtype=np.int16)
        reference[5:35, 16:48] = 245
        self.recognizer.reported_pixels = np.array([reference])
        self.recognizer.reported_pixel_labels = np.array([1])
        self.assertEqual(self.recognizer.recognize(image)[0], "First")

    def test_pixel_reference_caps_confidence_when_correcting_prediction(self):
        image = Image.new("RGB", (320, 200), "white")
        self.recognizer.reported_pixels = np.full(
            (1, 40, 64, 3), 255, dtype=np.int16
        )
        self.recognizer.reported_pixel_labels = np.array([1])
        self.recognizer.calibration_intercept = 10.0
        name, confidence, _ = self.recognizer.recognize(image)
        self.assertEqual(name, "Second")
        self.assertEqual(confidence, 50.0)

    def test_refinement_prediction_and_confidence(self):
        self.recognizer.refinement_class_ids = {0}
        self.recognizer.refinement_embeddings = np.array(
            [[0.9, 0.0], [0.85, 0.0], [0.75, 0.0]], dtype=np.float32
        )
        self.recognizer.refinement_labels = np.array([1, 1, 2])
        self.assert_prediction("Second", 0.15)

    def test_close_reference_refines_an_unrelated_initial_class(self):
        self.recognizer.refinement_class_ids = {1, 2}
        self.recognizer.refinement_embeddings = np.array(
            [[0.98, 0.0], [0.8, 0.0]], dtype=np.float32
        )
        self.recognizer.refinement_labels = np.array([1, 2])
        self.assert_prediction("Second", 0.18)

    def test_distant_reference_does_not_override_initial_class(self):
        self.recognizer.refinement_class_ids = {1, 2}
        self.recognizer.refinement_embeddings = np.array(
            [[0.95, 0.0], [0.8, 0.0]], dtype=np.float32
        )
        self.recognizer.refinement_labels = np.array([1, 2])
        self.assert_prediction("First", 0.1)

    def test_focused_prediction_and_confidence(self):
        self.recognizer.focused_class_id_set = {0}
        self.recognizer.focused_class_ids = np.array([1, 2])
        self.recognizer.focused_centroids = np.array(
            [[0.8, 0.0], [0.6, 0.0]], dtype=np.float32
        )
        self.assert_prediction("Second", 0.2)
        self.assertEqual(self.recognizer.session.run.call_count, 2)

    def test_form_focused_prediction_and_confidence(self):
        self.recognizer.classes = np.array(["Arceus", "Bug Arceus", "Third"])
        self.recognizer.form_focused_class_id_set = {0, 1}
        self.recognizer.form_focused_class_ids = np.array([0, 1])
        self.recognizer.form_focused_centroids = np.array(
            [[0.8, 0.0], [0.6, 0.0]], dtype=np.float32
        )

        self.assert_prediction("Arceus", 0.2)
        self.assertEqual(self.recognizer.session.run.call_count, 2)

    def test_form_focused_keeps_a_close_standard_reference(self):
        self.recognizer.classes = np.array(["Deerling", "Autumn Deerling", "Third"])
        self.recognizer.refinement_class_ids = {0}
        self.recognizer.refinement_embeddings = np.array(
            [[0.98, 0.0], [0.8, 0.0]], dtype=np.float32
        )
        self.recognizer.refinement_labels = np.array([0, 1])
        self.recognizer.form_focused_class_id_set = {0, 1}
        self.recognizer.form_focused_class_ids = np.array([0, 1])
        self.recognizer.form_focused_centroids = np.array(
            [[0.0, 1.0], [1.0, 0.0]], dtype=np.float32
        )

        self.assert_prediction("Deerling", 0.18)
        self.assertEqual(self.recognizer.session.run.call_count, 1)

    def test_palafin_mark_overrides_finizen_prediction(self):
        self.recognizer.classes = np.array(["Finizen", "Palafin", "Third"])
        self.recognizer.focused_class_id_set = {0, 1}
        self.recognizer.focused_class_ids = np.array([0, 1])
        self.recognizer.focused_centroids = np.array(
            [[1.0, 0.0], [0.8, 0.0]], dtype=np.float32
        )
        image = Image.new("RGB", (224, 224))
        ImageDraw.Draw(image).rectangle((93, 93, 118, 118), fill=(150, 150, 150))
        ImageDraw.Draw(image).rectangle((100, 100, 111, 111), fill=(255, 0, 120))

        name, confidence, _ = self.recognizer.recognize(image)

        self.assertEqual(name, "Palafin")
        self.assertLess(confidence, 50)

    def test_pink_without_grey_ring_does_not_mark_palafin(self):
        self.recognizer.classes = np.array(["Finizen", "Palafin", "Third"])
        self.recognizer.focused_class_id_set = {0, 1}
        self.recognizer.focused_class_ids = np.array([0, 1])
        self.recognizer.focused_centroids = np.array(
            [[0.8, 0.0], [1.0, 0.0]], dtype=np.float32
        )
        image = Image.new("RGB", (224, 224))
        ImageDraw.Draw(image).rectangle((100, 100, 111, 111), fill=(255, 0, 120))

        name, confidence, _ = self.recognizer.recognize(image)

        self.assertEqual(name, "Finizen")
        self.assertLess(confidence, 50)

    def test_small_pink_blobs_do_not_mark_palafin(self):
        self.recognizer.classes = np.array(["Finizen", "Palafin", "Third"])
        self.recognizer.focused_class_id_set = {0, 1}
        self.recognizer.focused_class_ids = np.array([0, 1])
        self.recognizer.focused_centroids = np.array(
            [[0.8, 0.0], [1.0, 0.0]], dtype=np.float32
        )
        image = Image.new("RGB", (224, 224), (150, 150, 150))
        ImageDraw.Draw(image).rectangle((100, 100, 103, 103), fill=(255, 0, 120))

        name, confidence, _ = self.recognizer.recognize(image)

        self.assertEqual(name, "Finizen")
        self.assertLess(confidence, 50)

    def test_missing_palafin_mark_overrides_palafin_prediction(self):
        self.recognizer.classes = np.array(["Finizen", "Palafin", "Third"])
        self.recognizer.focused_class_id_set = {0, 1}
        self.recognizer.focused_class_ids = np.array([0, 1])
        self.recognizer.focused_centroids = np.array(
            [[0.8, 0.0], [1.0, 0.0]], dtype=np.float32
        )

        name, confidence, _ = self.recognizer.recognize(self.image)

        self.assertEqual(name, "Finizen")
        self.assertLess(confidence, 50)

    def test_palafin_mark_error_keeps_model_prediction(self):
        self.recognizer.classes = np.array(["Finizen", "Palafin", "Third"])
        self.recognizer.focused_class_id_set = {0, 1}
        self.recognizer.focused_class_ids = np.array([0, 1])
        self.recognizer.focused_centroids = np.array(
            [[1.0, 0.0], [0.8, 0.0]], dtype=np.float32
        )

        with (
            patch(
                "pokemon_recognition._has_palafin_mark",
                side_effect=ValueError("invalid image"),
            ),
            patch("builtins.print") as print_mock,
        ):
            name, confidence, _ = self.recognizer.recognize(self.image)

        self.assertEqual(name, "Finizen")
        self.assertAlmostEqual(
            confidence, 100 / (1 + math.exp(0.6)), places=5
        )
        self.assertIn("keeping the model prediction", print_mock.call_args.args[0])

    def test_silvally_color_corrects_confused_forms(self):
        self.recognizer.classes = np.array(
            ["Poison Silvally", "Psychic Silvally", "Third"]
        )
        for color, initial, expected in (
            ((240, 40, 170), "Poison Silvally", "Psychic Silvally"),
            ((130, 40, 200), "Psychic Silvally", "Poison Silvally"),
        ):
            with self.subTest(expected=expected):
                self.recognizer.classes[:2] = [initial, expected]
                image = Image.new("RGB", (224, 224))
                for x in range(90, 110):
                    for y in range(90, 110):
                        image.putpixel((x, y), color)
                name, confidence, _ = self.recognizer.recognize(image)
                self.assertEqual(name, expected)
                self.assertLessEqual(confidence, 50)

    def test_yellow_silvally_accents_correct_electric_form(self):
        self.recognizer.classes = np.array(
            ["Bug Silvally", "Electric Silvally", "Third"]
        )
        image = Image.new("RGB", (224, 224), (20, 120, 20))
        draw = ImageDraw.Draw(image)
        draw.rectangle((65, 45, 158, 180), fill=(120, 120, 120))
        draw.rectangle((120, 70, 155, 100), fill=(255, 220, 0))

        name, confidence, _ = self.recognizer.recognize(image)

        self.assertEqual(name, "Electric Silvally")
        self.assertLessEqual(confidence, 50)

    def test_silvally_ambiguous_color_keeps_model_prediction(self):
        self.recognizer.classes = np.array(
            ["Poison Silvally", "Psychic Silvally", "Third"]
        )
        self.assert_prediction("Poison Silvally", 0.1)

    def test_silvally_color_does_not_override_other_species(self):
        image = Image.new("RGB", (224, 224), (240, 40, 170))
        self.assertEqual(self.recognizer.recognize(image)[0], "First")

    def test_mouse_refinement_corrects_confused_species(self):
        self.recognizer.classes = np.array(["Tandemaus", "Maushold", "Third"])
        self.recognizer.mouse_embeddings = np.array(
            [[0.8, 0.6], [1.0, 0.0]], dtype=np.float32
        )
        self.recognizer.mouse_labels = np.array([0, 1])

        name, _, _ = self.recognizer.recognize(self.image)

        self.assertEqual(name, "Maushold")

    def test_distant_mouse_refinement_keeps_original_prediction(self):
        self.recognizer.classes = np.array(["Tandemaus", "Maushold", "Third"])
        self.recognizer.mouse_embeddings = np.array(
            [[0.8, 0.6], [0.7, 0.7]], dtype=np.float32
        )
        self.recognizer.mouse_labels = np.array([0, 1])

        name, _, _ = self.recognizer.recognize(self.image)

        self.assertEqual(name, "Tandemaus")

    def test_mouse_refinement_does_not_change_other_species(self):
        self.recognizer.classes = np.array(["First", "Tandemaus", "Maushold"])
        self.recognizer.mouse_embeddings = np.array(
            [[0.8, 0.6], [1.0, 0.0]], dtype=np.float32
        )
        self.recognizer.mouse_labels = np.array([1, 2])

        name, _, _ = self.recognizer.recognize(self.image)

        self.assertEqual(name, "First")
        self.assertEqual(self.recognizer.session.run.call_count, 1)


class SpawnImageRecognitionTests(unittest.TestCase):
    def test_reported_herdier_is_not_furfrou_after_resize_or_jpeg(self):
        source = Path(__file__).parent / "fixtures" / "spawns" / "reported-herdier.png"
        recognizer = PokemonImageRecognizer()
        with Image.open(source) as image:
            for width in (232, 320, 384, 512, 600):
                resized = image.resize((width, round(width * image.height / image.width)))
                for variant in (resized, ImageOps.mirror(resized)):
                    with self.subTest(width=width, mirrored=variant is not resized):
                        self.assertEqual(recognizer.recognize(variant)[0], "Herdier")
            for quality in (50, 70, 90):
                with self.subTest(jpeg_quality=quality):
                    buffer = BytesIO()
                    image.save(buffer, format="JPEG", quality=quality)
                    buffer.seek(0)
                    with Image.open(buffer) as proxy:
                        self.assertEqual(recognizer.recognize(proxy)[0], "Herdier")

    def test_reported_trevenant_spawn_image(self):
        source = Path(__file__).parent / "fixtures" / "spawns" / "reported-trevenant-new.png"
        if not source.exists():
            self.skipTest("Reported Trevenant spawn image is not available")
        recognizer = PokemonImageRecognizer()
        with Image.open(source) as image:
            for variant in (image, image.resize((384, 240)), ImageOps.mirror(image)):
                self.assertEqual(recognizer.recognize(variant)[0], "Trevenant")

    def test_reported_dipplin_alolan_meowth_and_smoliv_spawn_images(self):
        source = Path(__file__).parent / "fixtures" / "spawns"
        recognizer = PokemonImageRecognizer()
        for filename, expected in (
            ("reported-dipplin.png", "Dipplin"),
            ("reported-alolan-meowth.png", "Alolan Meowth"),
            ("reported-smoliv.png", "Smoliv"),
        ):
            with self.subTest(pokemon=expected), Image.open(source / filename) as image:
                for variant in (image, ImageOps.mirror(image)):
                    self.assertEqual(recognizer.recognize(variant)[0], expected)

    def test_reported_pyroar_and_smearguru_spawn_images(self):
        source = Path(__file__).parent / "fixtures" / "spawns"
        recognizer = PokemonImageRecognizer()
        for filename, expected in (
            ("reported-pyroar.png", "Pyroar"),
            ("reported-smearguru-corrected.png", "Smearguru"),
        ):
            with self.subTest(pokemon=expected), Image.open(source / filename) as image:
                for variant in (image, ImageOps.mirror(image)):
                    self.assertEqual(recognizer.recognize(variant)[0], expected)

    def test_reported_smearguru_and_venipede_proxy_images(self):
        source = Path(__file__).parent / "fixtures" / "spawns"
        recognizer = PokemonImageRecognizer()
        for filename, expected in (
            ("reported-smearguru.png", "Smearguru"),
            ("reported-venipede.png", "Venipede"),
            ("reported-salandit.png", "Salandit"),
            ("reported-trevenant.png", "Trevenant"),
            ("reported-kubfu.png", "Kubfu"),
            ("reported-luxray.png", "Luxray"),
        ):
            with self.subTest(pokemon=expected), Image.open(source / filename) as image:
                for width in (232, 320, 384):
                    resized = image.resize(
                        (width, round(width * image.height / image.width))
                    )
                    for quality in (70, 80, 90):
                        with self.subTest(width=width, quality=quality):
                            buffer = BytesIO()
                            resized.save(buffer, format="WEBP", quality=quality)
                            buffer.seek(0)
                            with Image.open(buffer) as proxy:
                                self.assertEqual(
                                    recognizer.recognize(proxy)[0], expected
                                )

    def test_mouse_spawn_images_without_their_own_reference(self):
        root = Path("pokemon_images/training_data")
        names = ("Tandemaus", "Maushold", "Family of Three Maushold")
        paths = [
            (name, path)
            for name in names
            for path in sorted((root / name).glob("*"))
            if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        ]
        if not paths or any(not (root / name).is_dir() for name in names):
            self.skipTest("Mouse Pokémon training images are not available")
        recognizer = PokemonImageRecognizer()
        original_embeddings = recognizer.refinement_embeddings
        original_labels = recognizer.refinement_labels
        mouse_embeddings = recognizer.mouse_embeddings
        mouse_labels = recognizer.mouse_labels
        self.assertGreater(len(mouse_labels), 0)
        for name, path in paths:
            with self.subTest(path=path), Image.open(path) as image:
                class_id = int(np.flatnonzero(recognizer.classes == name)[0])
                vectors = []
                for preprocess_image in (preprocess, preprocess_mouse):
                    tensor = np.expand_dims(preprocess_image(image), axis=0)
                    vector = recognizer.session.run(
                        None, {recognizer.input_name: tensor}
                    )[0][0]
                    vectors.append(vector / np.linalg.norm(vector))
                for embeddings, labels, vector, prefix in (
                    (original_embeddings, original_labels, vectors[0], "refinement"),
                    (mouse_embeddings, mouse_labels, vectors[1], "mouse"),
                ):
                    scores = embeddings @ vector
                    scores = np.where(labels == class_id, scores, -1)
                    reference = int(np.argmax(scores))
                    self.assertGreater(scores[reference], 0.99)
                    keep = np.arange(len(labels)) != reference
                    setattr(recognizer, f"{prefix}_embeddings", embeddings[keep])
                    setattr(recognizer, f"{prefix}_labels", labels[keep])
                for variant in (image, ImageOps.mirror(image)):
                    self.assertEqual(recognizer.recognize(variant)[0], name)

    def test_reported_vullaby_spawn_image(self):
        source = Path("pokemon_images/training_data/Vullaby/reported-vullaby-spawn.png")
        if not source.exists():
            self.skipTest("Reported Vullaby spawn image is not available")
        recognizer = PokemonImageRecognizer()
        with Image.open(source) as image:
            for variant in (image, image.resize((384, 240)), ImageOps.mirror(image)):
                self.assertEqual(recognizer.recognize(variant)[0], "Vullaby")

    def test_reported_venipede_and_scyther_spawn_images(self):
        source = Path(__file__).parent / "fixtures" / "spawns"
        recognizer = PokemonImageRecognizer()
        for filename, expected in (
            ("venipede.png", "Venipede"),
            ("scyther.png", "Scyther"),
        ):
            with self.subTest(pokemon=expected), Image.open(source / filename) as image:
                variants = [image] + [
                    image.resize((width, round(width * image.height / image.width)))
                    for width in (512, 384, 360, 320, 280, 256, 232)
                ]
                for variant in variants:
                    self.assertEqual(recognizer.recognize(variant)[0], expected)

    def test_reported_blipbug_spawn_images(self):
        source = Path("pokemon_images/training_data/Blipbug")
        examples = (source / "image copy.png", source / "image copy 2.png")
        if not all(path.exists() for path in examples):
            self.skipTest("Reported Blipbug spawn images are not available")
        recognizer = PokemonImageRecognizer()
        for path in examples:
            with self.subTest(path=path), Image.open(path) as image:
                for variant in (image, image.resize((384, 240)), ImageOps.mirror(image)):
                    self.assertEqual(recognizer.recognize(variant)[0], "Blipbug")

    def test_deerling_seasonal_spawn_images(self):
        source = Path("pokemon_images/training_data")
        examples = (
            (source / "Deerling" / "1492074968702517368.jpg", "Deerling"),
            (source / "Summer Deerling" / "1515602630372626523.jpg", "Summer Deerling"),
            (source / "Autumn Deerling" / "1444837446721208340.jpg", "Autumn Deerling"),
            (source / "Winter Deerling" / "1445168416565624932.jpg", "Winter Deerling"),
        )
        if not all(path.exists() for path, _ in examples):
            self.skipTest("Deerling training images are not available")
        recognizer = PokemonImageRecognizer()
        for path, expected in examples:
            with self.subTest(path=path), Image.open(path) as image:
                self.assertEqual(recognizer.recognize(image)[0], expected)
                self.assertEqual(recognizer.recognize(ImageOps.mirror(image))[0], expected)

    def test_nidoran_gender_on_spawn_images(self):
        source = Path("pokemon_images/training_data")
        male = source / "Nidoran♂" / "1568160619629117440.jpg"
        if not male.exists():
            male = source / "Nidoran" / male.name
        examples = (
            (male, "Nidoran♂"),
            (source / "Nidoran" / "1524241235340951724.jpg", "Nidoran"),
        )
        if not all(path.exists() for path, _ in examples):
            self.skipTest("Nidoran training images are not available")
        recognizer = PokemonImageRecognizer()
        for path, expected in examples:
            with self.subTest(path=path), Image.open(path) as image:
                self.assertEqual(recognizer.recognize(image)[0], expected)
                self.assertEqual(recognizer.recognize(ImageOps.mirror(image))[0], expected)

    def test_cofagrigus_spawn_image(self):
        path = Path("pokemon_images/training_data/Cofagrigus/image.png")
        if not path.exists():
            self.skipTest("Cofagrigus training image is not available")
        with Image.open(path) as image:
            recognizer = PokemonImageRecognizer()
            self.assertEqual(recognizer.recognize(image)[0], "Cofagrigus")
            self.assertEqual(
                recognizer.recognize(image.resize((384, 240)))[0], "Cofagrigus"
            )

    def test_geodude_spawn_images(self):
        source = Path("pokemon_images/training_data")
        examples = (
            (source / "Geodude" / "image.png", "Geodude"),
            (source / "Alolan Geodude" / "1495047848734232667.jpg", "Alolan Geodude"),
        )
        if not all(path.exists() for path, _ in examples):
            self.skipTest("Geodude training images are not available")
        recognizer = PokemonImageRecognizer()
        for path, expected in examples:
            with self.subTest(path=path), Image.open(path) as image:
                self.assertEqual(recognizer.recognize(image)[0], expected)
                self.assertEqual(
                    recognizer.recognize(image.resize((384, 240)))[0], expected
                )

    def test_rattata_spawn_images(self):
        source = Path("pokemon_images/training_data")
        examples = (
            (source / "Rattata" / "image.png", "Rattata"),
            (source / "Alolan Rattata" / "1498361641966895127.jpg", "Alolan Rattata"),
        )
        if not all(path.exists() for path, _ in examples):
            self.skipTest("Rattata training images are not available")
        recognizer = PokemonImageRecognizer()
        for path, expected in examples:
            with self.subTest(path=path), Image.open(path) as image:
                self.assertEqual(recognizer.recognize(image)[0], expected)
                self.assertEqual(
                    recognizer.recognize(image.resize((384, 240)))[0], expected
                )
                self.assertEqual(recognizer.recognize(ImageOps.mirror(image))[0], expected)

    def test_reported_rattata_spawn_image(self):
        path = Path("pokemon_images/training_data/Rattata/image copy.png")
        if not path.exists():
            self.skipTest("Reported Rattata spawn image is not available")
        recognizer = PokemonImageRecognizer()
        with Image.open(path) as image:
            for variant in (image, image.resize((384, 240)), ImageOps.mirror(image)):
                self.assertEqual(recognizer.recognize(variant)[0], "Rattata")

    def test_psychic_and_poison_silvally_spawn_images(self):
        source = Path("pokemon_images/training_data")
        examples = (
            (source / "Psychic Silvally" / "1526794714702151751.jpg", "Psychic Silvally"),
            (source / "Poison Silvally" / "1507166422860562583.jpg", "Poison Silvally"),
        )
        if not all(path.exists() for path, _ in examples):
            self.skipTest("Silvally training images are not available")
        recognizer = PokemonImageRecognizer()
        for path, expected in examples:
            with self.subTest(path=path), Image.open(path) as image:
                for variant in (image, image.resize((384, 240)), ImageOps.mirror(image)):
                    self.assertEqual(recognizer.recognize(variant)[0], expected)


if __name__ == "__main__":
    unittest.main()

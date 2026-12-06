"""
CNN Model for Crop Health & Disease Detection
==============================================
Uses a pre-trained 38-class PlantVillage MobileNetV2 model
(neghani/plantvillage-mobilenetv2) stored locally under ml_models/plantvillage_cnn,
with optional fallback to legacy binary crop_health_model.pth.
"""
import json
import logging
import os
import tempfile
from typing import Any, Dict, List, Optional, Tuple

import torch
import torch.nn as nn
from PIL import Image
from torchvision import models, transforms

logger = logging.getLogger(__name__)

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_MODELS_DIR = os.path.join(os.path.dirname(_MODULE_DIR), "ml_models")
_HF_MODEL_DIR = os.path.join(_MODELS_DIR, "plantvillage_cnn")
_DEFAULT_MODEL_PATH = os.path.join(_MODELS_DIR, "crop_health_model.pth")

# PlantVillage MobileNetV2 preprocessing (matches preprocessor_config.json)
_hf_transform = transforms.Compose([
    transforms.Resize(256, interpolation=transforms.InterpolationMode.BILINEAR),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    transforms.Normalize([0.5, 0.5, 0.5], [0.5, 0.5, 0.5]),
])

# Legacy binary preprocessing pipeline
transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406],
                         [0.229, 0.224, 0.225]),
])

_model: Optional[Any] = None
_processor: Optional[Any] = None
_model_kind: Optional[str] = None  # "hf_multiclass" | "tv_multiclass" | "legacy_binary" | None
_model_loaded: bool = False
_id2label: Dict[int, str] = {}
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


class _TorchvisionProcessor:
    """Drop-in preprocessor matching HuggingFace MobileNetV2ImageProcessor."""

    def __call__(self, images, return_tensors: str = "pt"):
        if not isinstance(images, list):
            images = [images]
        return {"pixel_values": torch.stack([_hf_transform(im) for im in images])}


def _load_tv_from_safetensors(model_dir: str, device: str) -> Tuple[Any, Dict[int, str]]:
    """Load PlantVillage MobileNetV2 safetensors directly into torchvision without transformers."""
    from safetensors.torch import load_file

    with open(os.path.join(model_dir, "config.json"), "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    id2label = {int(k): v for k, v in cfg.get("id2label", {}).items()}
    num_classes = len(id2label) or 38

    sd = load_file(os.path.join(model_dir, "model.safetensors"))
    mapped: Dict[str, torch.Tensor] = {}
    for k, v in sd.items():
        if k.startswith("classifier."):
            mapped[k.replace("classifier.", "classifier.1.")] = v
        elif k.startswith("mobilenet_v2.conv_stem.first_conv."):
            sub = k.split("first_conv.", 1)[1].replace("convolution.", "0.").replace("normalization.", "1.")
            mapped[f"features.0.{sub}"] = v
        elif k.startswith("mobilenet_v2.conv_stem.conv_3x3."):
            sub = k.split("conv_3x3.", 1)[1].replace("convolution.", "0.").replace("normalization.", "1.")
            mapped[f"features.1.conv.0.{sub}"] = v
        elif k.startswith("mobilenet_v2.conv_stem.reduce_1x1."):
            sub = k.split("reduce_1x1.", 1)[1].replace("convolution.", "1.").replace("normalization.", "2.")
            mapped[f"features.1.conv.{sub}"] = v
        elif k.startswith("mobilenet_v2.conv_1x1."):
            sub = k.split("conv_1x1.", 1)[1].replace("convolution.", "0.").replace("normalization.", "1.")
            mapped[f"features.18.{sub}"] = v
        elif k.startswith("mobilenet_v2.layer."):
            rest = k[len("mobilenet_v2.layer."):]
            idx_s, rem = rest.split(".", 1)
            feat_idx = int(idx_s) + 2
            if rem.startswith("expand_1x1."):
                sub = rem.split("expand_1x1.", 1)[1].replace("convolution.", "0.").replace("normalization.", "1.")
                mapped[f"features.{feat_idx}.conv.0.{sub}"] = v
            elif rem.startswith("conv_3x3."):
                sub = rem.split("conv_3x3.", 1)[1].replace("convolution.", "0.").replace("normalization.", "1.")
                mapped[f"features.{feat_idx}.conv.1.{sub}"] = v
            elif rem.startswith("reduce_1x1."):
                sub = rem.split("reduce_1x1.", 1)[1].replace("convolution.", "2.").replace("normalization.", "3.")
                mapped[f"features.{feat_idx}.conv.{sub}"] = v

    tv_model = models.mobilenet_v2(weights=None, num_classes=num_classes)
    for mod in tv_model.modules():
        if isinstance(mod, nn.BatchNorm2d):
            mod.eps = 0.001
    tv_model.load_state_dict(mapped, strict=True)
    tv_model.eval()
    tv_model.to(device)
    return tv_model, id2label


def _format_disease_label(raw_label: str) -> str:
    """Turn 'Tomato___Early_blight' into 'Tomato - Early blight'."""
    if "___" in raw_label:
        crop, cond = raw_label.split("___", 1)
        crop = crop.replace("_", " ").replace(",", ", ").strip()
        cond = cond.replace("_", " ").strip()
        return f"{crop} - {cond}"
    return raw_label.replace("_", " ").strip()


def _confidence_bucket(prob: float, binary: bool = False) -> str:
    if binary:
        if prob > 0.8 or prob < 0.2:
            return "High"
        if prob > 0.65 or prob < 0.35:
            return "Medium"
        return "Low"
    if prob >= 0.8:
        return "High"
    if prob >= 0.5:
        return "Medium"
    return "Low"


def load_model(model_path: str = _DEFAULT_MODEL_PATH, device: str = DEVICE) -> Tuple[Optional[Any], Optional[Any], Optional[str]]:
    """
    Load the PlantVillage 38-class MobileNetV2 model (or legacy binary .pth).
    Returns (model, processor, model_kind).
    """
    global _id2label

    # Ensure HuggingFace caches point to a writable temp folder and stay offline
    os.environ.setdefault("HF_HOME", os.path.join(tempfile.gettempdir(), "hf_cache"))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    # 1. Prefer local Hugging Face 38-class PlantVillage MobileNetV2
    if os.path.isdir(_HF_MODEL_DIR) and os.path.exists(os.path.join(_HF_MODEL_DIR, "config.json")):
        try:
            from transformers import AutoImageProcessor, AutoModelForImageClassification

            model = AutoModelForImageClassification.from_pretrained(
                _HF_MODEL_DIR, local_files_only=True, low_cpu_mem_usage=False
            )
            model.eval()
            model.to(device)
            _id2label = {int(k): v for k, v in model.config.id2label.items()}
            try:
                processor = AutoImageProcessor.from_pretrained(
                    _HF_MODEL_DIR, local_files_only=True, use_fast=False
                )
            except Exception as proc_exc:
                logger.warning("AutoImageProcessor fallback to torchvision (%s)", proc_exc)
                processor = _TorchvisionProcessor()
            logger.info("PlantVillage 38-class MobileNetV2 loaded from %s", _HF_MODEL_DIR)
            return model, processor, "hf_multiclass"
        except Exception as exc:
            logger.error("Failed to load HF PlantVillage model from %s (%s); trying torchvision safetensors loader", _HF_MODEL_DIR, exc, exc_info=True)
            try:
                tv_model, id2label = _load_tv_from_safetensors(_HF_MODEL_DIR, device)
                _id2label = id2label
                logger.info("PlantVillage 38-class MobileNetV2 loaded via torchvision+safetensors from %s", _HF_MODEL_DIR)
                return tv_model, _TorchvisionProcessor(), "tv_multiclass"
            except Exception as tv_exc:
                logger.error("Torchvision safetensors fallback also failed: %s", tv_exc, exc_info=True)

    # 2. Fallback to legacy binary state_dict .pth
    if os.path.exists(model_path):
        try:
            model = models.mobilenet_v2(weights=None)
            model.classifier[1] = nn.Linear(model.last_channel, 1)
            model.load_state_dict(torch.load(model_path, map_location=device, weights_only=True))
            model.eval()
            logger.info("Legacy binary CNN model loaded from %s", model_path)
            return model.to(device), None, "legacy_binary"
        except Exception as exc:
            logger.error("Failed to load model from %s: %s", model_path, exc)

    logger.warning("No CNN model weights found in %s. Returning fallback predictions.", _MODELS_DIR)
    return None, None, None


def get_model() -> Optional[Any]:
    """Get the loaded model instance (lazy loading pattern)."""
    global _model, _processor, _model_kind, _model_loaded

    if not _model_loaded or _model is None:
        _model, _processor, _model_kind = load_model(_DEFAULT_MODEL_PATH, DEVICE)
        _model_loaded = _model is not None

    return _model


def _format_hf_logits(logits_1d: torch.Tensor, id2label: Dict[int, str], device: str) -> Dict[str, Any]:
    probs = torch.softmax(logits_1d, dim=-1).cpu()
    top3_probs, top3_indices = probs.topk(min(3, probs.shape[0]))

    top_idx = int(top3_indices[0].item())
    top_prob = float(top3_probs[0].item())
    top_raw = id2label.get(top_idx, f"Class_{top_idx}")
    is_healthy = "healthy" in top_raw.lower()

    healthy_prob = sum(
        float(probs[idx].item())
        for idx, lbl in id2label.items()
        if "healthy" in str(lbl).lower() and idx < probs.shape[0]
    )

    return {
        "probability": round(healthy_prob, 4),
        "class": "Healthy" if is_healthy else "Infested",
        "predicted_disease": _format_disease_label(top_raw),
        "raw_label": top_raw,
        "confidence": _confidence_bucket(top_prob, binary=False),
        "confidence_score": round(top_prob, 4),
        "top_predictions": [
            {
                "class": _format_disease_label(id2label.get(int(idx.item()), str(idx.item()))),
                "raw_label": id2label.get(int(idx.item()), str(idx.item())),
                "probability": round(float(p.item()), 4),
            }
            for p, idx in zip(top3_probs, top3_indices)
        ],
        "device": device,
    }


def predict_health(img_path: str, device: str = DEVICE) -> Dict[str, Any]:
    """Predict crop health & disease class from an image."""
    model = get_model()

    if model is None:
        return {
            "error": "Model not available",
            "probability": 0.5,
            "class": "Unknown",
            "confidence": "None",
            "fallback": True,
        }

    if not img_path or not os.path.exists(img_path):
        return {
            "error": f"Image file not found: {img_path}",
            "probability": 0.5,
            "class": "Unknown",
            "confidence": "None",
        }

    try:
        img = Image.open(img_path).convert("RGB")

        if _model_kind in ("hf_multiclass", "tv_multiclass") and _processor is not None:
            inputs = _processor(images=img, return_tensors="pt")
            pixel_values = inputs["pixel_values"].to(device)
            with torch.no_grad():
                outputs = model(pixel_values) if _model_kind == "tv_multiclass" else model(pixel_values=pixel_values)
            logits = outputs if _model_kind == "tv_multiclass" else outputs.logits
            id2label = _id2label or {int(k): v for k, v in model.config.id2label.items()}
            return _format_hf_logits(logits[0], id2label, device)

        # Legacy binary model path
        img_tensor = transform(img).unsqueeze(0).to(device)
        with torch.no_grad():
            output = model(img_tensor)
            prob = torch.sigmoid(output).item()

        return {
            "probability": float(prob),
            "class": "Healthy" if prob > 0.5 else "Infested",
            "confidence": _confidence_bucket(prob, binary=True),
            "device": device,
        }

    except Exception as e:
        logger.error("Prediction failed for %s: %s", img_path, e, exc_info=True)
        return {
            "error": "Prediction failed",
            "probability": 0.5,
            "class": "Unknown",
            "confidence": "None",
        }


def predict_health_batch(img_paths: List[str], device: str = DEVICE) -> List[Dict[str, Any]]:
    """Predict crop health for a batch of images in a single forward pass."""
    model = get_model()

    if model is None:
        fallback = {
            "error": "Model not available",
            "probability": 0.5,
            "class": "Unknown",
            "confidence": "None",
            "fallback": True,
        }
        return [dict(fallback) for _ in img_paths]

    results: List[Dict[str, Any]] = [None] * len(img_paths)  # type: ignore[assignment]
    valid_indices: List[int] = []
    images: List[Image.Image] = []

    for idx, path in enumerate(img_paths):
        if not path or not os.path.exists(path):
            results[idx] = {
                "error": f"Image file not found: {path}",
                "probability": 0.5,
                "class": "Unknown",
                "confidence": "None",
            }
            continue
        try:
            images.append(Image.open(path).convert("RGB"))
            valid_indices.append(idx)
        except Exception as exc:
            logger.error("Failed to load image %s: %s", path, exc)
            results[idx] = {
                "error": "Image load failed",
                "probability": 0.5,
                "class": "Unknown",
                "confidence": "None",
            }

    if images:
        try:
            if _model_kind in ("hf_multiclass", "tv_multiclass") and _processor is not None:
                inputs = _processor(images=images, return_tensors="pt")
                pixel_values = inputs["pixel_values"].to(device)
                with torch.no_grad():
                    outputs = model(pixel_values) if _model_kind == "tv_multiclass" else model(pixel_values=pixel_values)
                logits = outputs if _model_kind == "tv_multiclass" else outputs.logits
                id2label = _id2label or {int(k): v for k, v in model.config.id2label.items()}
                for i, idx in enumerate(valid_indices):
                    results[idx] = _format_hf_logits(logits[i], id2label, device)
            else:
                tensors = [transform(im) for im in images]
                batch = torch.stack(tensors).to(device)
                with torch.no_grad():
                    outputs = model(batch)
                    probs = torch.sigmoid(outputs).cpu().squeeze(-1).tolist()
                if isinstance(probs, float):
                    probs = [probs]
                for i, prob in enumerate(probs):
                    idx = valid_indices[i]
                    results[idx] = {
                        "probability": float(prob),
                        "class": "Healthy" if prob > 0.5 else "Infested",
                        "confidence": _confidence_bucket(prob, binary=True),
                        "device": device,
                    }
        except Exception as exc:
            logger.error("Batch inference failed: %s", exc, exc_info=True)
            for i in valid_indices:
                if results[i] is None:
                    results[i] = {
                        "error": "Batch prediction failed",
                        "probability": 0.5,
                        "class": "Unknown",
                        "confidence": "None",
                    }

    return results

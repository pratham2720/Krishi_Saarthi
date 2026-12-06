"""
CNN Model for Crop Health & Disease Detection
==============================================
Uses a pre-trained 38-class PlantVillage MobileNetV2 model
(neghani/plantvillage-mobilenetv2) stored locally under ml_models/plantvillage_cnn,
with optional fallback to legacy binary crop_health_model.pth.
"""
import logging
import os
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

# Legacy binary preprocessing pipeline
transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406],
                         [0.229, 0.224, 0.225]),
])

_model: Optional[Any] = None
_processor: Optional[Any] = None
_model_kind: Optional[str] = None  # "hf_multiclass" | "legacy_binary" | None
_model_loaded: bool = False
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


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
    # 1. Prefer local Hugging Face 38-class PlantVillage MobileNetV2
    if os.path.isdir(_HF_MODEL_DIR) and os.path.exists(os.path.join(_HF_MODEL_DIR, "config.json")):
        try:
            from transformers import AutoImageProcessor, AutoModelForImageClassification

            processor = AutoImageProcessor.from_pretrained(_HF_MODEL_DIR, local_files_only=True)
            model = AutoModelForImageClassification.from_pretrained(_HF_MODEL_DIR, local_files_only=True)
            model.eval()
            model.to(device)
            logger.info("PlantVillage 38-class MobileNetV2 loaded from %s", _HF_MODEL_DIR)
            return model, processor, "hf_multiclass"
        except Exception as exc:
            logger.error("Failed to load HF PlantVillage model from %s: %s", _HF_MODEL_DIR, exc)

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

    if not _model_loaded:
        _model, _processor, _model_kind = load_model(_DEFAULT_MODEL_PATH, DEVICE)
        _model_loaded = True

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

        if _model_kind == "hf_multiclass" and _processor is not None:
            inputs = _processor(images=img, return_tensors="pt")
            pixel_values = inputs["pixel_values"].to(device)
            with torch.no_grad():
                outputs = model(pixel_values=pixel_values)
            id2label = {int(k): v for k, v in model.config.id2label.items()}
            return _format_hf_logits(outputs.logits[0], id2label, device)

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
            if _model_kind == "hf_multiclass" and _processor is not None:
                inputs = _processor(images=images, return_tensors="pt")
                pixel_values = inputs["pixel_values"].to(device)
                with torch.no_grad():
                    outputs = model(pixel_values=pixel_values)
                id2label = {int(k): v for k, v in model.config.id2label.items()}
                for i, idx in enumerate(valid_indices):
                    results[idx] = _format_hf_logits(outputs.logits[i], id2label, device)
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

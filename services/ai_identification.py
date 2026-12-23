"""Genuine pluggable AI bird image and audio identification service.

IMPORTANT INTEGRITY GUARANTEE:
This module NEVER invents, randomizes, or hardcodes fake species predictions.
If no external provider or API credential is configured, it returns an honest
``provider_unconfigured`` status explaining exactly which environment variables
must be set to enable live recognition.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import requests
from flask import current_app


def get_ai_status() -> dict[str, Any]:
    """Summarize whether live image and audio AI providers are configured."""
    cfg = current_app.config
    img_provider = cfg.get("AI_IMAGE_PROVIDER", "none")
    img_ready = (
        (img_provider == "huggingface" and bool(cfg.get("HF_API_TOKEN")) and bool(cfg.get("HF_BIRD_IMAGE_MODEL")))
        or (img_provider == "gemini" and bool(cfg.get("GEMINI_API_KEY")))
        or (img_provider == "openai" and bool(cfg.get("OPENAI_API_KEY")))
        or (img_provider == "inaturalist" and bool(cfg.get("INATURALIST_API_TOKEN")))
    )

    aud_provider = cfg.get("AI_AUDIO_PROVIDER", "none")
    aud_ready = (
        (aud_provider == "huggingface" and bool(cfg.get("HF_API_TOKEN")) and bool(cfg.get("HF_BIRD_AUDIO_MODEL")))
        or (aud_provider == "custom" and bool(cfg.get("AUDIO_API_URL")))
    )

    return {
        "image_provider": img_provider,
        "image_configured": img_ready,
        "audio_provider": aud_provider,
        "audio_configured": aud_ready,
    }


def identify_bird_image(file_info: dict[str, Any]) -> dict[str, Any]:
    """Send a validated bird photograph to the configured real recognition provider."""
    cfg = current_app.config
    provider = cfg.get("AI_IMAGE_PROVIDER", "none")
    image_path = Path(file_info["stored_path"])
    raw_bytes = image_path.read_bytes()

    if provider == "huggingface" and cfg.get("HF_API_TOKEN"):
        return _call_huggingface_image(raw_bytes, cfg["HF_API_TOKEN"], cfg["HF_BIRD_IMAGE_MODEL"])

    if provider == "gemini" and cfg.get("GEMINI_API_KEY"):
        return _call_gemini_vision(
            raw_bytes,
            file_info["mime_type"],
            cfg["GEMINI_API_KEY"],
            cfg["GEMINI_VISION_MODEL"],
        )

    if provider == "openai" and cfg.get("OPENAI_API_KEY"):
        return _call_openai_vision(
            raw_bytes,
            file_info["mime_type"],
            cfg["OPENAI_API_KEY"],
            cfg["OPENAI_VISION_MODEL"],
        )

    if provider == "inaturalist" and cfg.get("INATURALIST_API_TOKEN"):
        return _call_inaturalist(
            raw_bytes,
            file_info["original_filename"],
            file_info["mime_type"],
            cfg["INATURALIST_API_TOKEN"],
            cfg["INATURALIST_API_URL"],
        )

    return {
        "status": "provider_unconfigured",
        "provider": provider or "none",
        "message": (
            "No live bird image AI service is currently configured. Your photograph was "
            "safely validated, and BirdBuddy did not fabricate any prediction. To enable "
            "real identification, configure an API provider in your local .env file."
        ),
        "setup_hint": [
            "Copy .env.example to .env",
            "Set AI_IMAGE_PROVIDER to huggingface, gemini, openai, or inaturalist",
            "Provide the corresponding API key/token and restart the Flask server",
        ],
        "predictions": [],
    }


def identify_bird_audio(file_info: dict[str, Any]) -> dict[str, Any]:
    """Send a validated bird-call recording to the configured audio recognition provider."""
    cfg = current_app.config
    provider = cfg.get("AI_AUDIO_PROVIDER", "none")
    audio_path = Path(file_info["stored_path"])
    raw_bytes = audio_path.read_bytes()

    if provider == "huggingface" and cfg.get("HF_API_TOKEN") and cfg.get("HF_BIRD_AUDIO_MODEL"):
        return _call_huggingface_audio(
            raw_bytes,
            file_info["mime_type"],
            cfg["HF_API_TOKEN"],
            cfg["HF_BIRD_AUDIO_MODEL"],
        )

    if provider == "custom" and cfg.get("AUDIO_API_URL"):
        return _call_custom_audio_api(
            raw_bytes,
            file_info["original_filename"],
            file_info["mime_type"],
            cfg["AUDIO_API_URL"],
            cfg.get("AUDIO_API_KEY", ""),
        )

    return {
        "status": "provider_unconfigured",
        "provider": provider or "none",
        "message": (
            "No live bird-call audio recognition service is currently configured. Your audio "
            "recording passed validation and can be played back below, and BirdBuddy did not "
            "generate any fake species match. Configure a real audio model endpoint in .env "
            "to enable live call identification."
        ),
        "setup_hint": [
            "Copy .env.example to .env",
            "Set AI_AUDIO_PROVIDER=custom with AUDIO_API_URL (e.g. a self-hosted BirdNET-Analyzer REST service)",
            "Or set AI_AUDIO_PROVIDER=huggingface with HF_API_TOKEN and HF_BIRD_AUDIO_MODEL",
        ],
        "predictions": [],
    }


def _call_huggingface_image(raw_bytes: bytes, token: str, model: str) -> dict[str, Any]:
    url = f"https://api-inference.huggingface.co/models/{model}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        resp = requests.post(url, headers=headers, data=raw_bytes, timeout=25)
        if resp.status_code != 200:
            return {
                "status": "error",
                "provider": "huggingface",
                "message": f"Hugging Face API returned HTTP {resp.status_code}. Check your model name and token.",
                "predictions": [],
            }
        data = resp.json()
        if isinstance(data, list):
            preds = [
                {
                    "common_name": str(item.get("label", "Unknown")),
                    "scientific_name": "",
                    "confidence": round(float(item.get("score", 0.0)) * 100, 1),
                    "notes": f"Model: {model}",
                }
                for item in data[:5]
                if isinstance(item, dict)
            ]
            return {
                "status": "completed",
                "provider": "huggingface",
                "message": f"Received {len(preds)} candidate match(es) from Hugging Face ({model}).",
                "predictions": preds,
            }
        return {
            "status": "error",
            "provider": "huggingface",
            "message": str(data.get("error", "Unexpected response format from Hugging Face API.")),
            "predictions": [],
        }
    except requests.RequestException as exc:
        return {
            "status": "error",
            "provider": "huggingface",
            "message": f"Could not reach Hugging Face Inference API: {exc.__class__.__name__}.",
            "predictions": [],
        }


def _call_gemini_vision(raw_bytes: bytes, mime_type: str, api_key: str, model: str) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    prompt = (
        "You are an ornithologist assisting a wild birdwatcher. Inspect the uploaded photo "
        "and return ONLY valid JSON with key 'predictions' containing up to 3 objects with "
        "keys: common_name (string), scientific_name (string), confidence (number 0-100), "
        "notes (brief field-mark rationale). If no wild bird is visible, return an empty list."
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": base64.b64encode(raw_bytes).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    try:
        resp = requests.post(url, params={"key": api_key}, json=payload, timeout=30)
        if resp.status_code != 200:
            return {
                "status": "error",
                "provider": "gemini",
                "message": f"Gemini API returned HTTP {resp.status_code}. Verify GEMINI_API_KEY and model name.",
                "predictions": [],
            }
        body = resp.json()
        text = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        preds = [
            {
                "common_name": str(item.get("common_name", "Unknown")),
                "scientific_name": str(item.get("scientific_name", "")),
                "confidence": round(float(item.get("confidence", 0.0)), 1),
                "notes": str(item.get("notes", "")),
            }
            for item in parsed.get("predictions", [])[:5]
        ]
        return {
            "status": "completed",
            "provider": "gemini",
            "message": f"Received {len(preds)} candidate match(es) from Gemini Vision ({model}).",
            "predictions": preds,
        }
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        return {
            "status": "error",
            "provider": "gemini",
            "message": f"Gemini identification request failed ({exc.__class__.__name__}).",
            "predictions": [],
        }


def _call_openai_vision(raw_bytes: bytes, mime_type: str, api_key: str, model: str) -> dict[str, Any]:
    url = "https://api.openai.com/v1/chat/completions"
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You assist wild birdwatchers. Return JSON with key 'predictions' containing "
                    "up to 3 items: {common_name, scientific_name, confidence (0-100), notes}. "
                    "If no wild bird is visible, return an empty list."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Identify the wild bird species in this photograph."},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                ],
            },
        ],
    }
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=30,
        )
        if resp.status_code != 200:
            return {
                "status": "error",
                "provider": "openai",
                "message": f"OpenAI API returned HTTP {resp.status_code}. Verify OPENAI_API_KEY and quota.",
                "predictions": [],
            }
        content = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        preds = [
            {
                "common_name": str(item.get("common_name", "Unknown")),
                "scientific_name": str(item.get("scientific_name", "")),
                "confidence": round(float(item.get("confidence", 0.0)), 1),
                "notes": str(item.get("notes", "")),
            }
            for item in parsed.get("predictions", [])[:5]
        ]
        return {
            "status": "completed",
            "provider": "openai",
            "message": f"Received {len(preds)} candidate match(es) from OpenAI Vision ({model}).",
            "predictions": preds,
        }
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        return {
            "status": "error",
            "provider": "openai",
            "message": f"OpenAI identification request failed ({exc.__class__.__name__}).",
            "predictions": [],
        }


def _call_inaturalist(
    raw_bytes: bytes,
    filename: str,
    mime_type: str,
    token: str,
    url: str,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    files = {"image": (filename, raw_bytes, mime_type)}
    try:
        resp = requests.post(url, headers=headers, files=files, timeout=25)
        if resp.status_code != 200:
            return {
                "status": "error",
                "provider": "inaturalist",
                "message": f"iNaturalist API returned HTTP {resp.status_code}. Verify your API token.",
                "predictions": [],
            }
        results = resp.json().get("results", [])
        preds = []
        for item in results[:5]:
            taxon = item.get("taxon") or {}
            score = item.get("combined_score") or item.get("vision_score") or 0.0
            preds.append(
                {
                    "common_name": taxon.get("preferred_common_name") or taxon.get("name") or "Unknown",
                    "scientific_name": taxon.get("name", ""),
                    "confidence": round(float(score), 1),
                    "notes": taxon.get("iconic_taxon_name", ""),
                }
            )
        return {
            "status": "completed",
            "provider": "inaturalist",
            "message": f"Received {len(preds)} candidate match(es) from iNaturalist Computer Vision.",
            "predictions": preds,
        }
    except (requests.RequestException, ValueError) as exc:
        return {
            "status": "error",
            "provider": "inaturalist",
            "message": f"iNaturalist request failed ({exc.__class__.__name__}).",
            "predictions": [],
        }


def _call_huggingface_audio(
    raw_bytes: bytes,
    mime_type: str,
    token: str,
    model: str,
) -> dict[str, Any]:
    url = f"https://api-inference.huggingface.co/models/{model}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": mime_type}
    try:
        resp = requests.post(url, headers=headers, data=raw_bytes, timeout=30)
        if resp.status_code != 200:
            return {
                "status": "error",
                "provider": "huggingface",
                "message": f"Hugging Face Audio API returned HTTP {resp.status_code}.",
                "predictions": [],
            }
        data = resp.json()
        if isinstance(data, list):
            preds = [
                {
                    "common_name": str(item.get("label", "Unknown")),
                    "scientific_name": "",
                    "confidence": round(float(item.get("score", 0.0)) * 100, 1),
                    "notes": f"Audio model: {model}",
                }
                for item in data[:5]
                if isinstance(item, dict)
            ]
            return {
                "status": "completed",
                "provider": "huggingface",
                "message": f"Received {len(preds)} candidate call match(es) from Hugging Face.",
                "predictions": preds,
            }
        return {
            "status": "error",
            "provider": "huggingface",
            "message": str(data.get("error", "Unexpected response from audio API.")),
            "predictions": [],
        }
    except requests.RequestException as exc:
        return {
            "status": "error",
            "provider": "huggingface",
            "message": f"Could not reach Hugging Face Audio API ({exc.__class__.__name__}).",
            "predictions": [],
        }


def _call_custom_audio_api(
    raw_bytes: bytes,
    filename: str,
    mime_type: str,
    url: str,
    api_key: str,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    files = {"audio": (filename, raw_bytes, mime_type)}
    try:
        resp = requests.post(url, headers=headers, files=files, timeout=35)
        if resp.status_code != 200:
            return {
                "status": "error",
                "provider": "custom",
                "message": f"Configured audio API returned HTTP {resp.status_code}.",
                "predictions": [],
            }
        body = resp.json()
        items = body.get("predictions") or body.get("results") or []
        preds = [
            {
                "common_name": str(item.get("common_name") or item.get("label") or "Unknown"),
                "scientific_name": str(item.get("scientific_name", "")),
                "confidence": round(float(item.get("confidence", item.get("score", 0.0))), 1),
                "notes": str(item.get("notes", "")),
            }
            for item in items[:5]
            if isinstance(item, dict)
        ]
        return {
            "status": "completed",
            "provider": "custom",
            "message": f"Received {len(preds)} candidate call match(es) from your audio service.",
            "predictions": preds,
        }
    except (requests.RequestException, ValueError) as exc:
        return {
            "status": "error",
            "provider": "custom",
            "message": f"Audio API request failed ({exc.__class__.__name__}).",
            "predictions": [],
        }

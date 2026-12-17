# Third-Party Notices — Explainer 3D Engine Blueprint

This standalone engine blueprint (`engine_blueprint/`, mirrored to `explainer-3d-engine`) integrates or adapts the following open-source and public-domain resources.

---

## 1. SFX Kit by Wyzowl (`wyzowl/sfx-kit` v1.0.0)

- **Project:** `SFX Kit by Wyzowl` (`wyzowl/sfx-kit` v1.0.0)
- **License:** `CC0-1.0` (Creative Commons Zero v1.0 Universal — Public Domain Dedication)
- **Repository:** `https://github.com/wyzowl/sfx-kit`
- **Hugging Face Mirror:** `https://huggingface.co/datasets/wyzowl/sfx-kit`
- **Pinned Commit SHA:** `92780e7ab0cdfb557497a988089c47f46e8c7412`
- **Pinned Tarball URL:** `https://github.com/wyzowl/sfx-kit/archive/92780e7ab0cdfb557497a988089c47f46e8c7412.tar.gz`
- **Pinned Tarball SHA-256:** `b8e5d7c65b72fc25d84b38a1f9df53f87eb59fb66f2583fbd4af6fa200776054`
- **Pinned `sounds.json` SHA-256:** `67f4debfc7077d15391a896bac71a5d12c5c596dc194564e6054a844a98c9726`
- **Storage & Integrity Policy:** `0%` `.wav` audio files are stored in git or on VPS disk. Runners fetch the pinned archive into ephemeral GitHub Actions cache (`actions/cache`, keyed on commit `92780e7ab0cdfb557497a988089c47f46e8c7412`) and verify tarball, `sounds.json`, and individual `.wav` SHA-256 digests fail-closed via `sfx_kit/wyzowl_sfx.py`.
- **Attribution Note:** Attribution is not legally required under `CC0-1.0`, and is included voluntarily (`"SFX Kit by Wyzowl" (https://github.com/wyzowl/sfx-kit)`).

---

## 2. Sub-Component Notices

- **Engine A (`engine_a/THIRD_PARTY_NOTICES.md`):** `Aaryan1524/Visualize` v3.2.0 (MIT License).
- **Engine B (`engine_b/THIRD_PARTY_NOTICES.md`):** `artemnovitckii/claude-animation-skills` @ `53f914f7c694b4d4db707e34ebf9af5b3fc18814` (MIT License).
- **Web WCAG 2.1 QA (`qa_web/THIRD_PARTY_NOTICES.md`):** `google-gemini/demolab` (`skills/nano-banana-parallax`) @ `482f4ef68d6faf4daca4443aca7a63d073f8f21d` (Apache License, Version 2.0).

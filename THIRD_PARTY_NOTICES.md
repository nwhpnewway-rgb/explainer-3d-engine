# Third-Party Notices — Explainer 3D Engine Blueprint

This standalone engine blueprint (`engine_blueprint/`, mirrored to `explainer-3d-engine`) integrates or adapts the following pinned open-source and public-domain resources under their respective SPDX licenses.

---

## 1. SFX Kit by Wyzowl (`wyzowl/sfx-kit` v1.0.0)

- **Project:** `SFX Kit by Wyzowl` (`wyzowl/sfx-kit` v1.0.0)
- **SPDX License:** `CC0-1.0` (Creative Commons Zero v1.0 Universal — Public Domain Dedication)
- **Repository:** `https://github.com/wyzowl/sfx-kit`
- **Hugging Face Mirror:** `https://huggingface.co/datasets/wyzowl/sfx-kit`
- **Pinned Commit SHA:** `92780e7ab0cdfb557497a988089c47f46e8c7412`
- **Pinned Tarball URL:** `https://github.com/wyzowl/sfx-kit/archive/92780e7ab0cdfb557497a988089c47f46e8c7412.tar.gz`
- **Pinned Tarball SHA-256:** `b8e5d7c65b72fc25d84b38a1f9df53f87eb59fb66f2583fbd4af6fa200776054`
- **Pinned `sounds.json` SHA-256:** `67f4debfc7077d15391a896bac71a5d12c5c596dc194564e6054a844a98c9726`
- **Storage & Integrity Policy:** `0%` `.wav` audio files are stored in git or on VPS disk. Runners fetch the pinned archive into ephemeral GitHub Actions cache (`actions/cache`, keyed on commit `92780e7ab0cdfb557497a988089c47f46e8c7412`) and verify tarball, `sounds.json`, and individual `.wav` SHA-256 digests fail-closed via `sfx_kit/wyzowl_sfx.py`.
- **Attribution Note:** Attribution is not legally required under `CC0-1.0`, and is included voluntarily (`"SFX Kit by Wyzowl" (https://github.com/wyzowl/sfx-kit)`).

---

## 2. Claude Animation Skills (`artemnovitckii/claude-animation-skills`)

- **Project:** `claude-animation-skills` (`zach-d-films`, `breakdown`, `map-route`, `graph`, `vox`, `stick-figure`, `anthropic`, and `kit/`)
- **Author:** Artem Novitckii (`artemnovitckii`)
- **Repository:** `https://github.com/artemnovitckii/claude-animation-skills`
- **Pinned Commit SHA:** `e225238a715e5533c0c8f1579eb159a2b849760a`
- **SPDX License:** `MIT` (MIT License, Copyright (c) 2026 Artem Novitckii)
- **Details:** See `engine_b/THIRD_PARTY_NOTICES.md`.

---

## 3. Three.js Skills (`CloudAI-X/threejs-skills`)

- **Project:** `threejs-skills`
- **Author:** CloudAI-X
- **Repository:** `https://github.com/CloudAI-X/threejs-skills`
- **Pinned Commit SHA:** `0e181866f095b5f06d005133876e926515390d95`
- **SPDX License:** `MIT` (MIT License, Copyright (c) 2026 CloudAI-X)
- **Usage:** Dark Technical Blueprint X-Ray materials, lighting, and edge-glow design guidance applied to `engine_a/`.

---

## 4. Cinematic Skills — Shot Director (`AustinZ21/cinematic-skills`)

- **Project:** `cinematic-skills` (`skills/shot-director` ONLY)
- **Author:** AustinZ21
- **Repository:** `https://github.com/AustinZ21/cinematic-skills`
- **Pinned Commit SHA:** `0e5b3fe575740cd022d9ffdec7b7568684c885a5`
- **SPDX License:** `MIT` (MIT License, Copyright (c) 2026 AustinZ21)
- **Usage:** Camera direction and shot choreography framework for Demo Showcase specs.

---

## 5. Rea Video — `VIDEO.md` Style Bible Framework (`JuneYaooo/rea-video`)

- **Project:** `rea-video` (`VIDEO.md` Style Bible framework, template, and schema)
- **Author:** JuneYaooo
- **Repository:** `https://github.com/JuneYaooo/rea-video`
- **Pinned Commit SHA:** `f3069512874086cb3f98d94c87a9e64300a61396`
- **SPDX License:** `Apache-2.0` (Apache License, Version 2.0, Copyright 2026 JuneYaooo)
- **NOTICE:** Includes `VIDEO.md` Style Bible formatting adapted from `rea-video` (Copyright 2026 JuneYaooo, licensed under the Apache License, Version 2.0).

---

## 6. Sub-Component Notices

- **Engine A (`engine_a/THIRD_PARTY_NOTICES.md`):** `Aaryan1524/Visualize` v3.2.0 (`MIT`) + `CloudAI-X/threejs-skills` @ `0e181866f095b5f06d005133876e926515390d95` (`MIT`).
- **Engine B (`engine_b/THIRD_PARTY_NOTICES.md`):** `artemnovitckii/claude-animation-skills` @ `e225238a715e5533c0c8f1579eb159a2b849760a` (`MIT`).
- **Web WCAG 2.1 QA (`qa_web/THIRD_PARTY_NOTICES.md`):** `google-gemini/demolab` (`skills/nano-banana-parallax`) @ `482f4ef68d6faf4daca4443aca7a63d073f8f21d` (`Apache-2.0`).

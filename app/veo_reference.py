from __future__ import annotations

import json

# Reference values for Veo on Vertex AI video generation API.
# These are documented enums/constraints used by the publisher model endpoints.

SUPPORTED_ASPECT_RATIOS = ["16:9", "9:16"]
SUPPORTED_RESOLUTIONS = ["720p", "1080p"]
SUPPORTED_COMPRESSION_QUALITY = ["optimized", "lossless"]

# Veo 3 duration options in seconds.
# Docs say Veo 3 models accept: 4, 6, or 8 (default 8).
VEO3_DURATION_SECONDS = [4, 6, 8]

# sampleCount accepted range: 1-4.
SAMPLE_COUNT_RANGE = [1, 2, 3, 4]


def as_dict() -> dict:
    return {
        "aspectRatio": SUPPORTED_ASPECT_RATIOS,
        "resolution": SUPPORTED_RESOLUTIONS,
        "compressionQuality": SUPPORTED_COMPRESSION_QUALITY,
        "durationSeconds_veo3": VEO3_DURATION_SECONDS,
        "sampleCount": SAMPLE_COUNT_RANGE,
    }


def main() -> int:
    print(json.dumps(as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

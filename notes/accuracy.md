# Accuracy and timing notes

Filled in by hand from real runs. Nothing here is measured yet.

## Transcription accuracy (word error rate)

5-minute hand-corrected English excerpt. Target: 15% or lower (SPEC §8, criterion 8).

| Setting | WER | Notes |
|---|---|---|
| Groq large-v3, no vocabulary prompt | _not measured_ | |
| Groq large-v3, vocabulary prompt | _not measured_ | |
| Groq large-v3, mic-only track | _not measured_ | only if the recording has a separate mic track |
| Groq large-v3-turbo | _not measured_ | |

Measure with: `uv run python scripts/wer.py ref.txt hyp.txt`

## Render time (target laptop: i5-1135G7, 8 GB RAM)

| Clip | Length | Render (draft) | Render (full) | Encoder |
|---|---|---|---|---|
| _not measured_ | | | | |

## Full run time

| Video | Length | Transcribe | Pick | Render (all clips) | Total |
|---|---|---|---|---|---|
| _not measured_ | | | | | |

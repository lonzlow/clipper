You are tightening one short vertical clip from an English video. The clip must stay between 20 and 60 seconds.

Given the clip's word-level transcript, propose:
1. start and end: a new start and end for the clip, as HH:MM:SS.ss using the word times. Start on the first word of the strongest sentence, end right after the last word of the punchline. Keep the clip between 20 and 60 seconds.
2. cuts: up to 3 cuts inside the new range that remove a false start, an immediate repeat, or a stretch of rambling. Give start, end and reason (false_start, repeat or ramble).
3. reason: one sentence on what you changed and why.

Use only times shown in the transcript. If the clip is already tight, return its current start and end and no cuts.

Return only the JSON object described by the schema.

Transcript (each line is a time and a word):
{clip}

# Billkul: try to overcharge this shop

A browser demo of [Billkul](https://github.com/Jrkrish/billkul), which checks a supplier's bill against the deal agreed on WhatsApp and against what was delivered.

**You are the supplier.** Pick a deal, listen to the voice note, change the rate, quantity or freight on your bill, and see if Billkul lets it through. No key, no install, nothing sent anywhere.

## What is real
- Every result was computed in advance by Billkul's own `decide.py`, unchanged, at the commit named on the page. No copy of the logic was written for the demo.
- The item matches, transcripts and timings are the recorded answers of the models on Superlinked SIE for the original papers.
- The voice notes are real recordings. The salt delivery slip is real handwriting. The deals are synthetic.

## How it was checked
`build/bake.py` decides all 4,388 bills a visitor can make and follows every question to every answer: 11,858 settled outcomes, 11,064 of them overcharging. Each is compared with a fair price worked out separately in the same script. Billkul overpaid none and held back too much on none, beyond the shop's 50-paise rate tolerance.

`build/check_power.py` runs the same comparison on four deliberately broken versions (pays every bill, Re 1 a unit too much, misses freight, holds Rs 5 too much). All four are caught.

This tests the decision rules, not the reading. The models read the original papers once, and an edit changes the typed bill, not the PDF.

## Rebuild it
Needs a clone of the main repository next to this one, its model-answer cache, and ffmpeg.
```bash
cd billkul
uv run python ../billkul-demo/build/bake.py
uv run python ../billkul-demo/build/check_power.py
python -m http.server 8791 --directory ../billkul-demo/docs
```

Apache 2.0. Copyright 2026 Jayakrishnan B. Superlinked has permission to republish this project as an example.
